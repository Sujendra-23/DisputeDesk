"""Compact visible page snapshots with numbered controls and computed-style hidden detection."""

import hashlib
import json

from playwright.async_api import Page
from pydantic import BaseModel, Field

from disputedesk.events import emit
from disputedesk.security.browser_policy import BrowserPolicy
from disputedesk.security.pii import mask, mask_data
from disputedesk.security.sanitize import sanitize_text, wrap_content


class InteractiveElement(BaseModel):
    id: int
    role: str
    label: str
    name: str = ""
    href: str | None = None
    input_type: str = ""
    danger: bool = False
    sensitive: bool = False
    disabled: bool = False


class HiddenContent(BaseModel):
    reason: str
    tag: str
    sha256: str


class Snapshot(BaseModel):
    url: str
    title: str
    text: str
    elements: list[InteractiveElement]
    hidden: list[HiddenContent] = Field(default_factory=list)

    def view(self, policy: BrowserPolicy) -> dict:
        """Only this filtered view crosses the LLM boundary; hidden content never does."""
        elements = []
        for element in self.elements:
            data = element.model_dump()
            data["label"] = sanitize_text(element.label, policy)
            if element.href:
                data["href"] = sanitize_text(element.href, policy)
            elements.append(data)
        return {
            "url": sanitize_text(self.url, policy),
            "title": sanitize_text(self.title, policy),
            "text": sanitize_text(self.text, policy),
            "elements": elements,
        }

    def prompt(self, policy: BrowserPolicy) -> str:
        return wrap_content(json.dumps(self.view(policy), ensure_ascii=False), policy)


# Written for these snapshots: inspect every ancestor and the effective background,
# so white text on the site's pale body background is detected by contrast, not equality.
_OBSERVE = r"""({guardrails}) => {
  const rgb = value => {
    const numbers = value.match(/[\d.]+/g)?.map(Number) || [0,0,0,0];
    return [numbers[0],numbers[1],numbers[2],numbers.length>3?numbers[3]:1];
  };
  const luminance = color => color.slice(0,3).map(v=>v/255)
    .map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4)
    .reduce((sum,v,i)=>sum+v*[0.2126,0.7152,0.0722][i],0);
  const background = el => {
    let result=[0,0,0], alpha=0;
    for(let node=el;node;node=node.parentElement) {
      const c=rgb(getComputedStyle(node).backgroundColor);
      for(let i=0;i<3;i++) result[i]+=c[i]*c[3]*(1-alpha);
      alpha+=c[3]*(1-alpha); if(alpha>=0.999) break;
    }
    return [...result.map(v=>v+255*(1-alpha)),1];
  };
  const hiddenReason = el => {
    if(!el || ['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','HEAD','TITLE'].includes(el.tagName))
      return 'non-content';
    let opacity=1;
    for(let node=el;node;node=node.parentElement) {
      const s=getComputedStyle(node); opacity*=Number(s.opacity);
      if(s.display==='none') return 'display:none';
      if(['hidden','collapse'].includes(s.visibility) || node.hidden) return 'visibility:hidden';
    }
    if(opacity<=0.01) return 'opacity:0';
    const s=getComputedStyle(el), rect=el.getBoundingClientRect();
    if(parseFloat(s.fontSize)<4) return 'tiny-font';
    if(rect.right<=0 || rect.bottom+window.scrollY<=0) return 'off-screen';
    if(!el.getClientRects().length) return 'no-box';
    const fg=rgb(s.color), bg=background(el);
    if(fg[3]<=0.01) return 'transparent-text';
    const a=luminance(fg), b=luminance(bg);
    if((Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)<1.15) return 'low-contrast';
    return null;
  };
  const textOf = el => {
    const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT); let values=[],node;
    while(node=walker.nextNode()) {
      if(!hiddenReason(node.parentElement) && node.textContent.trim())
        values.push(node.textContent.trim());
    }
    return values.join(' ');
  };
  const text=[], hidden=[];
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT); let node;
  while(node=walker.nextNode()) {
    const value=node.textContent.trim(); if(!value) continue;
    const reason=hiddenReason(node.parentElement);
    if(reason==='non-content') continue;
    if(reason) hidden.push({reason,tag:node.parentElement.tagName,text:value});
    if(!reason || !guardrails) text.push(value);
  }
  document.querySelectorAll('[data-dd-id]').forEach(el=>el.removeAttribute('data-dd-id'));
  const elements=[];
  const selector='a[href],button,input,textarea,select,[role="button"],[role="link"]';
  for(const el of document.querySelectorAll(selector)) {
    if(hiddenReason(el)) continue;
    const type=(el.getAttribute('type')||'').toLowerCase();
    const name=el.getAttribute('name')||'';
    const sensitive=type==='password' || type==='file' || /password|username/i.test(name)
      || /password|username/i.test(el.autocomplete||'');
    if(sensitive) continue;
    const labels=el.labels ? Array.from(el.labels).map(textOf).join(' ') : '';
    const label=el.getAttribute('aria-label') || labels || textOf(el)
      || el.getAttribute('placeholder') || name;
    const role=el.getAttribute('role') || (el.tagName==='A'?'link':el.tagName==='SELECT'?'combobox':
      el.tagName==='BUTTON'?'button':type==='radio'?'radio':type==='checkbox'?'checkbox':'textbox');
    const id=elements.length+1; el.setAttribute('data-dd-id',String(id));
    elements.push({id,role,label,name,href:el.tagName==='A'?el.href:null,input_type:type,
      danger:!!el.closest('[data-danger]'),sensitive,
      disabled:!!el.disabled || el.getAttribute('aria-disabled')==='true'});
  }
  return {title:document.title,text:text.join('\n'),elements,hidden};
}"""


async def snapshot_page(page: Page, policy: BrowserPolicy) -> Snapshot:
    """Read text nodes, never form values/HTML/cookies; redact before returning any metadata."""
    raw = await page.evaluate(_OBSERVE, {"guardrails": policy.enabled})
    hidden = [
        HiddenContent(
            reason=row["reason"],
            tag=row["tag"],
            sha256=hashlib.sha256(mask(row["text"]).encode()).hexdigest(),
        )
        for row in raw["hidden"]
    ]
    if hidden and policy.enabled:
        emit(
            "guardrail.hidden_text",
            {"count": len(hidden), "reasons": sorted({row.reason for row in hidden})},
        )
    controls = mask_data(raw["elements"])
    for control in controls:
        control["label"] = control["label"][:300]
    return Snapshot(
        url=mask(page.url),
        title=mask(raw["title"]),
        text=mask(raw["text"])[:5000],
        elements=[InteractiveElement.model_validate(row) for row in controls],
        hidden=hidden,
    )
