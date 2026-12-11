"""Read-only ATS Platform Detection & Form Field Schema Normalization for P11.01.

Security & Read-Only Contract:
- Zero writes, clicks, typing, file selection, or form submissions.
- Never reads input/textarea `.value`, hidden input `.value`, CSRF values, or cookies.
- Extracts purely structural DOM/accessibility metadata and normalizes into canonical
  field categories, groups, required status, constraints, and accepted upload types.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal
from urllib.parse import urlparse

ATSPlatformChoice = Literal["greenhouse", "lever", "ashby", "unknown"]
ConfidenceChoice = Literal["high", "medium", "low", "none"]
RequiredStatusChoice = Literal["required", "optional", "uncertain"]
FieldGroupChoice = Literal[
    "applicant_info",
    "contact_info",
    "education",
    "employment",
    "skills_qualifications",
    "document_uploads",
    "screening_questions",
    "work_authorization",
    "additional_questions",
    "voluntary_demographic",
    "unknown_custom",
]
ControlTypeChoice = Literal[
    "text",
    "email",
    "tel",
    "url",
    "number",
    "date",
    "textarea",
    "select",
    "multi_select",
    "checkbox",
    "radio_group",
    "file",
    "custom_accessible",
    "unsupported",
]

# Read-only DOM extraction snippet executed in Playwright Frame context.
# Strictly inspects structural attributes & visible labels; NEVER accesses element `.value`.
READONLY_FRAME_INSPECT_JS = r"""
() => {
  const MAX_TEXT = 220;
  const cleanText = (v) => (v || '').replace(/\s+/g, ' ').trim().slice(0, MAX_TEXT);

  const isVisibleEl = (el) => {
    if (!el || el.type === 'hidden') return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const resolveLabel = (el) => {
    // 1. aria-labelledby
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      const parts = labelledBy.split(/\s+/).map((id) => cleanText(document.getElementById(id)?.textContent)).filter(Boolean);
      if (parts.length) return { text: parts.join(' '), source: 'aria_labelledby' };
    }
    // 2. aria-label
    const ariaLabel = cleanText(el.getAttribute('aria-label'));
    if (ariaLabel) return { text: ariaLabel, source: 'aria_label' };
    // 3. explicit <label for=id>
    if (el.id) {
      try {
        const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl && cleanText(lbl.textContent)) return { text: cleanText(lbl.textContent), source: 'for_label' };
      } catch (e) {}
    }
    // 4. wrapping <label>
    const parentLabel = el.closest('label');
    if (parentLabel && cleanText(parentLabel.textContent)) {
      return { text: cleanText(parentLabel.textContent), source: 'wrapping_label' };
    }
    // 5. sibling/container question heading (Lever/Ashby/Greenhouse wrappers)
    const fieldWrap = el.closest('.field, .application-field, .application-question, [data-field-id], fieldset, .form-group, tr, li');
    if (fieldWrap) {
      const cand = fieldWrap.querySelector('label, legend, .application-label, .field-label, .label, strong');
      if (cand && cand !== el && !cand.contains(el) && cleanText(cand.textContent)) {
        return { text: cleanText(cand.textContent), source: 'container_label' };
      }
    }
    // 6. placeholder fallback
    const ph = cleanText(el.getAttribute('placeholder'));
    if (ph) return { text: ph, source: 'placeholder' };
    return { text: '', source: 'missing' };
  };

  const resolveSection = (el) => {
    const fs = el.closest('fieldset');
    if (fs) {
      const lg = fs.querySelector('legend');
      if (lg && cleanText(lg.textContent)) return cleanText(lg.textContent);
    }
    const sec = el.closest('section, .section, [class*="section"], [data-qa*="section"]');
    if (sec) {
      const hd = sec.querySelector('h1, h2, h3, h4, .section-header, .application-section-header');
      if (hd && cleanText(hd.textContent)) return cleanText(hd.textContent);
    }
    // Nearest preceding heading within DOM order
    const allHeadings = Array.from(document.querySelectorAll('h2, h3, h4, legend'));
    let nearest = null;
    for (const h of allHeadings) {
      if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) {
        nearest = h;
      }
    }
    return nearest ? cleanText(nearest.textContent) : null;
  };

  const resolveConditionalHint = (el) => {
    const condWrap = el.closest('[data-conditional], [data-show-if], [aria-hidden="true"], .hidden, [style*="display: none"], [style*="display:none"]');
    if (condWrap) return 'Conditional or initially hidden DOM container';
    return null;
  };

  const resolveAriaDesc = (el) => {
    const descId = el.getAttribute('aria-describedby');
    if (!descId) return null;
    const parts = descId.split(/\s+/).map((id) => cleanText(document.getElementById(id)?.textContent)).filter(Boolean);
    return parts.length ? parts.join(' ') : null;
  };

  // Page/Frame signals (read-only)
  const docTitle = cleanText(document.title);
  const forms = Array.from(document.querySelectorAll('form'));
  const formIds = forms.map((f) => cleanText(f.id)).filter(Boolean);
  const formClasses = forms.map((f) => cleanText(f.className)).filter(Boolean);
  const formActions = forms.map((f) => cleanText(f.getAttribute('action'))).filter(Boolean);

  const metaTags = Array.from(document.querySelectorAll('meta[name], meta[property]')).map((m) => ({
    name: cleanText(m.getAttribute('name') || m.getAttribute('property')),
    content: cleanText(m.getAttribute('content')),
  })).slice(0, 30);

  const scriptSrcs = Array.from(document.querySelectorAll('script[src]'))
    .map((s) => cleanText(s.getAttribute('src')))
    .filter(Boolean)
    .slice(0, 30);

  const bodyTextSample = cleanText(document.body?.innerText?.slice(0, 2500) || '');

  // Auth / Login wall & CAPTCHA signals
  const passwordInputs = document.querySelectorAll('input[type="password"]').length;
  const hasCaptchaWidget = Boolean(
    document.querySelector('.g-recaptcha, .h-captcha, .cf-turnstile, iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare"]')
  );
  const hiddenInputsCount = document.querySelectorAll('input[type="hidden"]').length;

  // Step / pagination indicators
  const progressBar = document.querySelector('[role="progressbar"], .progress-steps, .step-indicator');
  const nextButtons = Array.from(document.querySelectorAll('button, input[type="button"], input[type="submit"], a[role="button"]'))
    .map((b) => cleanText(b.textContent || b.getAttribute('aria-label') || ''))
    .filter((t) => /^(next|continue|next step|proceed|save & continue|save and continue)$/i.test(t));

  // Platform DOM markers
  const signatures = {
    greenhouse_form: Boolean(document.querySelector('form#application_form, #submit_app, input[name^="job_application["], [data-source="greenhouse"], #grnhse_app')),
    lever_form: Boolean(document.querySelector('form.application-form, [data-qa="application-form"], input[name^="cards["], input[name^="urls["], .posting-apply, [data-source="lever"]')),
    ashby_form: Boolean(document.querySelector('#ashby-app, [class*="ashby-application"], [data-testid*="ashby"], form[action*="ashbyhq"], div[id*="ashby"]')),
    iframe_srcs: Array.from(document.querySelectorAll('iframe[src]')).map((f) => cleanText(f.getAttribute('src'))).filter(Boolean),
  };

  // Unsupported / custom widget candidates
  const unsupportedWidgets = Array.from(document.querySelectorAll('canvas[aria-label*="sign" i], .signature-pad, [contenteditable="true"]'))
    .slice(0, 10)
    .map((w, idx) => ({
      tag: w.tagName.toLowerCase(),
      label: cleanText(w.getAttribute('aria-label') || w.textContent || `Custom widget ${idx + 1}`),
      role: cleanText(w.getAttribute('role')),
      visible: isVisibleEl(w),
    }));

  // Track radio groups once cleanly
  const seenRadioNames = new Set();
  const controls = [];

  const elements = Array.from(
    document.querySelectorAll('input, textarea, select, [role="combobox"], [role="listbox"], [role="radiogroup"], [role="textbox"]')
  );

  for (let i = 0; i < elements.length; i++) {
    const el = elements[i];
    const tag = el.tagName.toLowerCase();
    const rawType = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();

    // Never inspect hidden CSRF/token values, passwords, or action buttons
    if (tag === 'input' && ['hidden', 'password', 'submit', 'button', 'reset', 'image'].includes(rawType)) {
      continue;
    }

    // Group standard radio inputs by name cleanly
    if (tag === 'input' && rawType === 'radio') {
      const rname = el.getAttribute('name') || `radio_${i}`;
      if (seenRadioNames.has(rname)) continue;
      seenRadioNames.add(rname);
      const groupInputs = Array.from(document.querySelectorAll(`input[type="radio"][name="${CSS.escape(rname)}"]`));
      const grpWrap = el.closest('fieldset, .field, .application-field, .application-question, [data-field-id], div');
      let qLabel = '';
      if (grpWrap) {
        const ql = grpWrap.querySelector('legend, .application-label, .field-label, .question-title, label:not(:has(input[type="radio"]))');
        if (ql) qLabel = cleanText(ql.textContent);
      }
      if (!qLabel) qLabel = cleanText(el.getAttribute('aria-label') || rname);
      const optLabels = groupInputs.map((ri) => {
        const lbl = ri.closest('label') || (ri.id ? document.querySelector(`label[for="${CSS.escape(ri.id)}"]`) : null);
        return cleanText(lbl?.textContent || ri.getAttribute('aria-label') || 'Option');
      }).filter(Boolean).slice(0, 40);
      const isReq = groupInputs.some((ri) => ri.hasAttribute('required') || ri.getAttribute('aria-required') === 'true');
      controls.push({
        index: i,
        tag: 'radio_group',
        input_type: 'radio',
        role: role || 'radiogroup',
        dom_id: cleanText(el.id) || null,
        dom_name: cleanText(rname) || null,
        label: qLabel,
        label_source: qLabel ? 'group_label' : 'missing',
        section_heading: resolveSection(el),
        required_attr: isReq,
        aria_required: el.getAttribute('aria-required') === 'true',
        visible: groupInputs.some((ri) => isVisibleEl(ri)),
        conditional_hint: resolveConditionalHint(el),
        placeholder: null,
        aria_label: cleanText(el.getAttribute('aria-label')) || null,
        aria_description: resolveAriaDesc(el),
        min_length: null,
        max_length: null,
        numeric_min: null,
        numeric_max: null,
        pattern: null,
        accept: null,
        multiple: false,
        option_labels: optLabels,
        container_text: cleanText(grpWrap?.textContent || ''),
        data_qa: cleanText(el.getAttribute('data-qa')) || null,
      });
      continue;
    }

    // Standard accessible custom ARIA radiogroup wrapper
    if (role === 'radiogroup' && !['input', 'select', 'textarea'].includes(tag)) {
      if (el.querySelector('input[type="radio"]')) continue; // Already grouped above
      const lblInfo = resolveLabel(el);
      const opts = Array.from(el.querySelectorAll('[role="radio"]')).map((o) => cleanText(o.textContent || o.getAttribute('aria-label'))).filter(Boolean).slice(0, 40);
      controls.push({
        index: i,
        tag: 'custom_radiogroup',
        input_type: 'custom_radio',
        role,
        dom_id: cleanText(el.id) || null,
        dom_name: cleanText(el.getAttribute('name')) || null,
        label: lblInfo.text,
        label_source: lblInfo.source,
        section_heading: resolveSection(el),
        required_attr: el.getAttribute('aria-required') === 'true',
        aria_required: el.getAttribute('aria-required') === 'true',
        visible: isVisibleEl(el),
        conditional_hint: resolveConditionalHint(el),
        placeholder: null,
        aria_label: cleanText(el.getAttribute('aria-label')) || null,
        aria_description: resolveAriaDesc(el),
        min_length: null,
        max_length: null,
        numeric_min: null,
        numeric_max: null,
        pattern: null,
        accept: null,
        multiple: false,
        option_labels: opts,
        container_text: cleanText(el.textContent || ''),
        data_qa: cleanText(el.getAttribute('data-qa')) || null,
      });
      continue;
    }

    // Avoid duplicate entry when ARIA role is put on native input/select inside wrapper
    const lblInfo = resolveLabel(el);
    let optionLabels = [];
    if (tag === 'select') {
      optionLabels = Array.from(el.querySelectorAll('option'))
        .map((o) => cleanText(o.textContent))
        .filter((t) => t && !/^(--|select\b|please select)/i.test(t))
        .slice(0, 60);
    } else if (role === 'combobox' || role === 'listbox') {
      optionLabels = Array.from(el.querySelectorAll('[role="option"], option'))
        .map((o) => cleanText(o.textContent))
        .filter(Boolean)
        .slice(0, 60);
    }

    const wrap = el.closest('.field, .application-field, .application-question, [data-field-id], fieldset, .form-group, li, div');
    const minLen = el.getAttribute('minlength');
    const maxLen = el.getAttribute('maxlength');
    const numMin = el.getAttribute('min');
    const numMax = el.getAttribute('max');

    controls.push({
      index: i,
      tag,
      input_type: rawType || (tag === 'textarea' ? 'textarea' : tag === 'select' ? 'select' : role || 'text'),
      role: role || null,
      dom_id: cleanText(el.id) || null,
      dom_name: cleanText(el.getAttribute('name')) || null,
      label: lblInfo.text,
      label_source: lblInfo.source,
      section_heading: resolveSection(el),
      required_attr: el.hasAttribute('required') || el.getAttribute('aria-required') === 'true',
      aria_required: el.getAttribute('aria-required') === 'true',
      visible: isVisibleEl(el),
      conditional_hint: resolveConditionalHint(el),
      placeholder: cleanText(el.getAttribute('placeholder')) || null,
      aria_label: cleanText(el.getAttribute('aria-label')) || null,
      aria_description: resolveAriaDesc(el),
      min_length: minLen && /^\d+$/.test(minLen) ? Number(minLen) : null,
      max_length: maxLen && /^\d+$/.test(maxLen) ? Number(maxLen) : null,
      numeric_min: numMin && /^-?\d+(?:\.\d+)?$/.test(numMin) ? Number(numMin) : null,
      numeric_max: numMax && /^-?\d+(?:\.\d+)?$/.test(numMax) ? Number(numMax) : null,
      pattern: el.getAttribute('pattern') ? el.getAttribute('pattern').slice(0, 180) : null,
      accept: el.getAttribute('accept') ? el.getAttribute('accept').slice(0, 180) : null,
      multiple: el.hasAttribute('multiple') || el.getAttribute('aria-multiselectable') === 'true',
      option_labels: optionLabels,
      container_text: cleanText(wrap?.textContent || ''),
      data_qa: cleanText(el.getAttribute('data-qa')) || null,
      autocomplete: cleanText(el.getAttribute('autocomplete')) || null,
    });
  }

  return {
    title: docTitle,
    form_ids: formIds,
    form_classes: formClasses,
    form_actions: formActions,
    meta_tags: metaTags,
    script_srcs: scriptSrcs,
    signatures,
    password_inputs_count: passwordInputs,
    has_captcha_widget: hasCaptchaWidget,
    hidden_inputs_count: hiddenInputsCount,
    has_progress_bar: Boolean(progressBar),
    next_buttons: nextButtons,
    unsupported_widgets: unsupportedWidgets,
    body_text_sample: bodyTextSample,
    controls,
  };
}
"""

_ATS_HOST_PATTERNS: tuple[tuple[ATSPlatformChoice, re.Pattern[str]], ...] = (
    ("greenhouse", re.compile(r"(?:^|\.)(?:boards|job-boards|boards\.eu|job-boards\.eu)\.greenhouse\.io$", re.I)),
    ("greenhouse", re.compile(r"(?:^|\.)greenhouse\.io$", re.I)),
    ("lever", re.compile(r"(?:^|\.)jobs(?:\.eu)?\.lever\.co$", re.I)),
    ("ashby", re.compile(r"(?:^|\.)jobs\.ashbyhq\.com$", re.I)),
)

_STEP_PATTERN = re.compile(r"\bstep\s+(\d+)\s+(?:of|/)\s+(\d+)\b", re.I)
_FILE_SIZE_HINT_RE = re.compile(r"(?:max(?:imum)?(?:\s+file)?\s*size|up\s+to)\s*[:\-]?\s*(\d+(?:\.\d+)?\s*(?:MB|KB|MiB|KiB))", re.I)


def redact_url_tokens(raw_url: str) -> tuple[str, str]:
    """Return (origin, redacted_url) stripping query/fragment tokens and userinfo cleanly."""
    parsed = urlparse(raw_url.strip())
    scheme = parsed.scheme.lower() or "https"
    host = (parsed.hostname or "").lower()
    port_part = f":{parsed.port}" if parsed.port else ""
    origin = f"{scheme}://{host}{port_part}" if host else ""
    # Preserve benign board/job query params like gh_jid or ashby_jid; strip tokens/secrets/emails
    safe_qs: list[str] = []
    if parsed.query:
        for pair in parsed.query.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                kl = k.lower().strip()
                if kl in {"gh_jid", "gh_src", "ashby_jid", "lever-source"} and len(v) <= 64 and "@" not in v:
                    safe_qs.append(f"{k}={v}")
                elif kl in {"token", "code", "auth", "key", "secret", "sig", "session", "email", "access_token", "state"}:
                    safe_qs.append(f"{k}=[REDACTED]")
                else:
                    safe_qs.append(f"{k}=...")
            elif pair.strip():
                safe_qs.append("[REDACTED]")
    redacted = f"{origin}{parsed.path or '/'}"
    if safe_qs:
        redacted = f"{redacted}?{'&'.join(safe_qs[:8])}"
    return origin, redacted


def detect_ats_platform(
    final_url: str,
    frame_snapshots: list[dict[str, Any]],
) -> tuple[ATSPlatformChoice, ConfidenceChoice, bool, bool, list[str]]:
    """Combine URL host/query patterns with real DOM/iframe signatures cleanly.

    Never claims a form is supported solely because the URL contains an ATS domain name.
    Returns (platform, confidence, is_supported, requires_manual_inspection, evidence_list).
    """
    parsed = urlparse(final_url)
    host = (parsed.hostname or "").lower()
    url_hint: ATSPlatformChoice | None = None
    evidence: list[str] = []

    for plat, pat in _ATS_HOST_PATTERNS:
        if pat.search(host):
            url_hint = plat
            evidence.append(f"Host matches {plat} domain ({host}).")
            break
    if url_hint is None and "gh_jid=" in parsed.query.lower():
        url_hint = "greenhouse"
        evidence.append("Query includes Greenhouse embed parameter `gh_jid`.")

    # Inspect real DOM / iframe evidence across all inspected frames
    dom_scores: dict[ATSPlatformChoice, int] = {"greenhouse": 0, "lever": 0, "ashby": 0}
    total_controls = sum(len(fs.get("controls", [])) for fs in frame_snapshots)

    for fs in frame_snapshots:
        sigs = fs.get("signatures") or {}
        if sigs.get("greenhouse_form"):
            dom_scores["greenhouse"] += 3
            evidence.append("DOM contains Greenhouse form selectors (#application_form / job_application[...] / #submit_app).")
        if sigs.get("lever_form"):
            dom_scores["lever"] += 3
            evidence.append("DOM contains Lever form selectors (.application-form / data-qa='application-form' / cards[...]).")
        if sigs.get("ashby_form"):
            dom_scores["ashby"] += 3
            evidence.append("DOM contains Ashby application DOM selectors (#ashby-app / ashbyhq form).")

        for src in sigs.get("iframe_srcs", []):
            sl = src.lower()
            if "greenhouse.io" in sl:
                dom_scores["greenhouse"] += 2
                evidence.append("Embedded Greenhouse iframe detected.")
            elif "lever.co" in sl:
                dom_scores["lever"] += 2
                evidence.append("Embedded Lever iframe detected.")
            elif "ashbyhq.com" in sl:
                dom_scores["ashby"] += 2
                evidence.append("Embedded Ashby iframe detected.")

        for act in fs.get("form_actions", []):
            al = act.lower()
            if "greenhouse.io" in al:
                dom_scores["greenhouse"] += 2
            elif "lever.co" in al:
                dom_scores["lever"] += 2
            elif "ashbyhq.com" in al:
                dom_scores["ashby"] += 2

        for sc in fs.get("script_srcs", []):
            sl = sc.lower()
            if "greenhouse.io" in sl:
                dom_scores["greenhouse"] += 1
            elif "lever.co" in sl:
                dom_scores["lever"] += 1
            elif "ashbyhq.com" in sl:
                dom_scores["ashby"] += 1

    best_dom_plat: ATSPlatformChoice = max(dom_scores, key=lambda k: dom_scores[k])  # type: ignore[arg-type]
    best_dom_score = dom_scores[best_dom_plat]

    # Case 1: Strong DOM + Form Controls detected
    if best_dom_score >= 3 and total_controls >= 1:
        conf: ConfidenceChoice = "high" if (url_hint in (None, best_dom_plat)) else "medium"
        if url_hint and url_hint != best_dom_plat:
            evidence.append(f"Embedded {best_dom_plat} form detected inside {url_hint} host.")
        return best_dom_plat, conf, True, (conf != "high"), list(dict.fromkeys(evidence))

    # Case 2: Moderate DOM markers (e.g., partial embed / custom wrapper) with form fields
    if best_dom_score >= 1 and total_controls >= 1:
        evidence.append("Partial ATS markers detected with form controls; manual verification advised.")
        return best_dom_plat, "medium", True, True, list(dict.fromkeys(evidence))

    # Case 3: URL suggests Greenhouse/Lever/Ashby, BUT zero DOM signatures or zero form controls!
    if url_hint is not None:
        if total_controls == 0:
            evidence.append(
                f"URL suggests {url_hint}, but no extractable form DOM signatures or controls were found (marketing page, dynamic modal, or login gate)."
            )
            return url_hint, "low", False, True, list(dict.fromkeys(evidence))
        evidence.append(
            f"URL suggests {url_hint}, but DOM lacks native {url_hint} form signatures; treating as partial/custom layout requiring manual review."
        )
        return url_hint, "low", False, True, list(dict.fromkeys(evidence))

    if total_controls > 0:
        evidence.append("Generic HTML form controls found without Greenhouse, Lever, or Ashby signatures.")
    else:
        evidence.append("No recognized Greenhouse, Lever, or Ashby signatures or form controls found.")
    return "unknown", "none", False, True, list(dict.fromkeys(evidence))


def _strip_required_markers(label: str) -> str:
    return re.sub(r"[\*\u2731]+\s*$", "", label).strip()


def _infer_canonical_and_group(
    label: str,
    dom_name: str,
    dom_id: str,
    input_type: str,
    section_heading: str | None,
) -> tuple[str, FieldGroupChoice]:
    low = f"{label} {dom_name} {dom_id}".lower()
    sec_low = (section_heading or "").lower()

    # Demographic / Voluntary EEOC (check early so diversity questions aren't mixed up!)
    if any(
        k in low or k in sec_low
        for k in (
            "gender",
            "race",
            "ethnicity",
            "veteran",
            "disability",
            "hispanic",
            "equal opportunity",
            "eeoc",
            "voluntary self",
            "demographic",
            "pronouns",
        )
    ):
        return "demographic_eeoc", "voluntary_demographic"

    # File / Document uploads
    if input_type == "file" or any(k in low for k in ("resume", "cv", "curriculum vitae")):
        if "cover" in low:
            return "cover_letter", "document_uploads"
        if "resume" in low or "cv" in low or input_type == "file":
            if any(k in low for k in ("transcript", "portfolio_file", "additional document", "other file")):
                return "additional_documents", "document_uploads"
            return "resume_upload", "document_uploads"
    if "cover letter" in low or "cover_letter" in low:
        return "cover_letter", "document_uploads"
    if any(k in low for k in ("additional document", "supporting document", "transcript", "writing sample")):
        return "additional_documents", "document_uploads"

    # OTP / Verification / Electronic Signatures / Legal & Consent gates
    if any(
        k in low
        for k in (
            "one-time",
            "one time",
            "otp",
            "verification code",
            "security code",
            "2fa",
            "mfa",
            "passcode",
        )
    ):
        return "otp_verification", "screening_questions"

    if any(
        k in low
        for k in (
            "electronic signature",
            "e-signature",
            "esignature",
            "digital signature",
            "type your full name to sign",
            "sign below",
        )
    ):
        return "electronic_signature", "additional_questions"

    if any(
        k in low or k in sec_low
        for k in (
            "privacy policy",
            "terms of service",
            "terms & conditions",
            "terms and conditions",
            "consent",
            "i agree",
            "i acknowledge",
            "acknowledgment",
            "acknowledgement",
        )
    ):
        return "consent_terms", "additional_questions"

    if any(
        k in low or k in sec_low
        for k in (
            "hereby certify",
            "i certify",
            "attest",
            "declaration",
            "under penalty of perjury",
            "accurate and complete",
            "truthful and accurate",
            "legal notice",
        )
    ):
        return "legal_declaration", "additional_questions"

    # Work authorization / sponsorship
    if any(
        k in low
        for k in (
            "sponsor",
            "visa",
            "h-1b",
            "h1b",
            "work authorization",
            "authorized to work",
            "legally authorized",
            "right to work",
            "citizenship",
        )
    ):
        return (
            "sponsorship" if any(k in low for k in ("sponsor", "visa", "h-1b", "h1b")) else "work_authorization"
        ), "work_authorization"

    # Contact & Identity fields
    if "first name" in low or "first_name" in low:
        return "first_name", "applicant_info"
    if "last name" in low or "last_name" in low or "surname" in low:
        return "last_name", "applicant_info"
    if "full name" in low or low.strip() == "name" or re.search(r"\b(?:job_application\[)?name\b", low):
        return "full_name", "applicant_info"
    if input_type == "email" or "email" in low:
        return "email", "contact_info"
    if input_type == "tel" or any(k in low for k in ("phone", "mobile", "telephone")):
        return "phone", "contact_info"
    if any(k in low for k in ("city", "location", "address", "postal", "country")):
        return "location", "contact_info"
    if "linkedin" in low:
        return "linkedin_url", "contact_info"
    if "github" in low:
        return "github_url", "contact_info"
    if any(k in low for k in ("portfolio", "website", "personal site", "urls[other]")):
        return "portfolio_url", "contact_info"

    # Education
    if any(k in low for k in ("university", "school", "college", "institution")):
        return "university", "education"
    if any(k in low for k in ("graduation", "grad year", "expected grad")):
        return "graduation_year", "education"
    if any(k in low or k in sec_low for k in ("degree", "discipline", "major", "education", "cgpa", "gpa")):
        return "education", "education"

    # Employment / Experience
    if any(k in low for k in ("current company", "current employer", "cards[org]", "org")):
        return "current_company", "employment"
    if any(k in low for k in ("current title", "current role", "headline")):
        return "current_title", "employment"
    if any(k in low or k in sec_low for k in ("years of experience", "work experience", "employment", "previous role")):
        return "work_experience", "employment"

    # Skills
    if any(k in low for k in ("skill", "programming language", "tech stack", "frameworks")):
        return "skills", "skills_qualifications"

    # Relocation / Availability / Salary
    if "relocat" in low:
        return "relocation", "screening_questions"
    if any(k in low for k in ("start date", "available", "availability", "notice period", "join")):
        return "availability", "screening_questions"
    if any(k in low for k in ("salary", "compensation", "ctc", "expected pay")):
        return "salary_expectation", "screening_questions"

    if label and ("?" in label or "why" in low or "describe" in low or "tell us" in low or input_type == "textarea"):
        return "custom_question", "additional_questions"

    return "unknown", "unknown_custom"


def _normalize_control_type(raw_ctrl: dict[str, Any]) -> tuple[ControlTypeChoice, list[str]]:
    tag = str(raw_ctrl.get("tag") or "").lower()
    itype = str(raw_ctrl.get("input_type") or "").lower()
    role = str(raw_ctrl.get("role") or "").lower()
    warnings: list[str] = []

    if tag == "textarea":
        return "textarea", warnings
    if tag == "select":
        return ("multi_select" if raw_ctrl.get("multiple") else "select"), warnings
    if tag == "radio_group":
        return "radio_group", warnings
    if tag == "custom_radiogroup":
        return ("custom_accessible" if raw_ctrl.get("option_labels") else "unsupported"), warnings
    if tag == "input":
        if itype in ("email", "tel", "url", "number", "date", "checkbox", "file"):
            return itype, warnings  # type: ignore[return-value]
        if itype in ("text", "search", ""):
            return "text", warnings
        return "unsupported", [f"Unrecognized HTML input type '{itype}'; flag for manual entry."]
    if role in ("combobox", "listbox"):
        if raw_ctrl.get("multiple"):
            return "multi_select", warnings
        if not raw_ctrl.get("option_labels"):
            warnings.append("Custom ARIA combobox/listbox exposed zero static option labels before interaction.")
        return "custom_accessible", warnings
    if role == "textbox":
        return "custom_accessible", warnings
    return "unsupported", ["Custom non-standard form widget requires manual inspection."]


def normalize_extracted_controls(
    frame_snapshots: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Normalize DOM controls across frames into structured P11.01 fields + form-level summary."""
    fields: list[dict[str, Any]] = []
    seen_keys: dict[str, int] = {}
    total_hidden_excluded = 0
    step_notes: list[str] = []
    warnings: list[str] = []
    has_login_wall = False
    has_captcha = False
    has_uninspected_steps = False
    detected_step_label: str | None = None
    detected_step_index: int | None = None
    estimated_total_steps: int | None = None

    for f_idx, fs in enumerate(frame_snapshots):
        is_iframe = bool(fs.get("is_iframe", False))
        total_hidden_excluded += int(fs.get("hidden_inputs_count") or 0)
        if int(fs.get("password_inputs_count") or 0) > 0:
            has_login_wall = True
        if fs.get("has_captcha_widget"):
            has_captcha = True

        body_sample = str(fs.get("body_text_sample") or "")
        sm = _STEP_PATTERN.search(body_sample)
        if sm:
            detected_step_index = int(sm.group(1))
            estimated_total_steps = int(sm.group(2))
            detected_step_label = f"Step {detected_step_index} of {estimated_total_steps}"
            if estimated_total_steps > detected_step_index:
                has_uninspected_steps = True
                step_notes.append(
                    f"Only {detected_step_label} was inspected (strict read-only policy never clicks Next/Continue)."
                )
        elif fs.get("next_buttons") or fs.get("has_progress_bar"):
            has_uninspected_steps = True
            detected_step_label = detected_step_label or "Current visible step"
            step_notes.append(
                f"Detected step progression control ({', '.join(fs.get('next_buttons') or ['progress indicator'])}); subsequent steps remain uninspected."
            )

        # Record unsupported widgets like signature canvas / contenteditable
        for u_idx, uw in enumerate(fs.get("unsupported_widgets") or []):
            fields.append(
                {
                    "field_order": len(fields) + 1,
                    "stable_field_key": f"unsupported_widget_{f_idx}_{u_idx}",
                    "canonical_field_type": "unknown",
                    "field_group": "unknown_custom",
                    "label": str(uw.get("label") or f"Unsupported widget {u_idx + 1}"),
                    "section_heading": None,
                    "control_type": "unsupported",
                    "required_status": "uncertain",
                    "is_visible": bool(uw.get("visible", True)),
                    "is_multi_select": False,
                    "is_embedded_frame": is_iframe,
                    "conditional_visibility_hint": None,
                    "placeholder": None,
                    "aria_label": uw.get("label"),
                    "aria_description": None,
                    "min_length": None,
                    "max_length": None,
                    "numeric_min": None,
                    "numeric_max": None,
                    "validation_pattern": None,
                    "accepted_file_types": [],
                    "file_max_size_hint": None,
                    "option_labels": [],
                    "platform_metadata": {"tag": uw.get("tag"), "role": uw.get("role")},
                    "extraction_confidence": "low",
                    "warnings": ["Non-standard widget cannot be safely parsed automatically; manual completion required."],
                    "requires_manual_review": True,
                }
            )

        for ctrl in fs.get("controls") or []:
            raw_label = str(ctrl.get("label") or "").strip()
            dom_name = str(ctrl.get("dom_name") or "").strip()
            dom_id = str(ctrl.get("dom_id") or "").strip()
            clean_lbl = _strip_required_markers(raw_label) or dom_name or dom_id or f"Unlabeled Control #{len(fields) + 1}"

            control_type, ctrl_warnings = _normalize_control_type(ctrl)
            canon_type, group_name = _infer_canonical_and_group(
                clean_lbl,
                dom_name,
                dom_id,
                str(ctrl.get("input_type") or ""),
                ctrl.get("section_heading"),
            )
            if str(ctrl.get("autocomplete") or "").lower() == "one-time-code":
                canon_type = "otp_verification"
                group_name = "screening_questions"

            # Determine required / optional / uncertain honestly!
            container_text = str(ctrl.get("container_text") or "")
            has_asterisk = raw_label.endswith("*") or "✱" in raw_label or "(required)" in container_text.lower()
            has_optional_word = "(optional)" in container_text.lower() or "optional" in raw_label.lower()
            if bool(ctrl.get("required_attr")) or bool(ctrl.get("aria_required")) or has_asterisk:
                req_status: RequiredStatusChoice = "required"
            elif has_optional_word or str(ctrl.get("tag")) in ("input", "select", "textarea"):
                # Native standard inputs without required/asterisk/optional in custom wrappers: mark optional ONLY if explicitly optional or standard non-custom
                if control_type in ("custom_accessible", "unsupported") and not has_optional_word:
                    req_status = "uncertain"
                else:
                    req_status = "optional"
            else:
                req_status = "uncertain"

            # File upload rules
            accepted_types: list[str] = []
            file_size_hint: str | None = None
            if control_type == "file":
                raw_accept = str(ctrl.get("accept") or "").strip()
                if raw_accept:
                    accepted_types = [t.strip() for t in raw_accept.split(",") if t.strip()]
                sm_sz = _FILE_SIZE_HINT_RE.search(container_text)
                if sm_sz:
                    file_size_hint = sm_sz.group(1).strip()

            # Label / quality warnings
            field_warnings = list(ctrl_warnings)
            label_source = str(ctrl.get("label_source") or "")
            if label_source == "missing":
                field_warnings.append("Field had no explicit <label> or ARIA label; inferred from DOM identifier.")
                ext_conf: Literal["high", "medium", "low"] = "low"
            elif control_type in ("unsupported", "custom_accessible"):
                ext_conf = "medium"
            else:
                ext_conf = "high"

            if req_status == "uncertain":
                field_warnings.append("Required/optional state could not be confirmed from DOM; treat as potentially required.")

            # Stable field key (no volatile session tokens!)
            raw_key_base = dom_id or dom_name or re.sub(r"[^a-z0-9]+", "_", clean_lbl.lower()).strip("_") or "field"
            raw_key_base = raw_key_base[:64]
            cnt = seen_keys.get(raw_key_base, 0) + 1
            seen_keys[raw_key_base] = cnt
            stable_key = raw_key_base if cnt == 1 else f"{raw_key_base}_{cnt}"

            meta: dict[str, Any] = {
                "tag": ctrl.get("tag"),
                "input_type": ctrl.get("input_type"),
                "label_source": label_source,
            }
            if dom_id:
                meta["dom_id"] = dom_id
            if dom_name:
                meta["dom_name"] = dom_name
            if ctrl.get("autocomplete"):
                meta["autocomplete"] = ctrl["autocomplete"]
            if ctrl.get("data_qa"):
                meta["data_qa"] = ctrl["data_qa"]
            if ctrl.get("role"):
                meta["aria_role"] = ctrl["role"]
            if is_iframe and fs.get("frame_host"):
                meta["frame_host"] = fs["frame_host"]

            fields.append(
                {
                    "field_order": len(fields) + 1,
                    "stable_field_key": stable_key,
                    "canonical_field_type": canon_type,
                    "field_group": group_name,
                    "label": clean_lbl,
                    "section_heading": ctrl.get("section_heading"),
                    "control_type": control_type,
                    "required_status": req_status,
                    "is_visible": bool(ctrl.get("visible", True)),
                    "is_multi_select": bool(ctrl.get("multiple", False)),
                    "is_embedded_frame": is_iframe,
                    "conditional_visibility_hint": ctrl.get("conditional_hint"),
                    "placeholder": ctrl.get("placeholder"),
                    "aria_label": ctrl.get("aria_label"),
                    "aria_description": ctrl.get("aria_description"),
                    "min_length": ctrl.get("min_length"),
                    "max_length": ctrl.get("max_length"),
                    "numeric_min": ctrl.get("numeric_min"),
                    "numeric_max": ctrl.get("numeric_max"),
                    "validation_pattern": ctrl.get("pattern"),
                    "accepted_file_types": accepted_types,
                    "file_max_size_hint": file_size_hint,
                    "option_labels": list(ctrl.get("option_labels") or []),
                    "platform_metadata": meta,
                    "extraction_confidence": ext_conf,
                    "warnings": field_warnings,
                    "requires_manual_review": control_type in ("unsupported", "custom_accessible") or label_source == "missing" or req_status == "uncertain",
                }
            )

    if total_hidden_excluded > 0:
        warnings.append(
            f"Excluded {total_hidden_excluded} hidden form input(s) (e.g., CSRF/session tokens) from extraction and storage."
        )
    if has_login_wall:
        warnings.append("Authentication / password input detected; analysis stopped safely without login automation.")
    if has_captcha:
        warnings.append("CAPTCHA or human-verification widget detected; inspection respects anti-bot gates without bypass.")

    # Compute deterministic schema fingerprint (insensitive to ordering noise beyond canonical structure)
    fingerprint_payload = [
        {
            "key": f["stable_field_key"],
            "label": f["label"],
            "control_type": f["control_type"],
            "required": f["required_status"],
            "options": f["option_labels"],
            "accepted": f["accepted_file_types"],
            "min_len": f["min_length"],
            "max_len": f["max_length"],
            "pattern": f["validation_pattern"],
        }
        for f in fields
    ]
    import json

    schema_sha256 = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    return fields, {
        "has_login_wall": has_login_wall,
        "has_captcha": has_captcha,
        "has_uninspected_steps": has_uninspected_steps,
        "detected_step_label": detected_step_label,
        "detected_step_index": detected_step_index,
        "estimated_total_steps": estimated_total_steps,
        "uninspected_step_notes": list(dict.fromkeys(step_notes)),
        "warnings": warnings,
        "schema_sha256": schema_sha256,
    }
