# Data Classification, PII Gate & Privacy Policy (`P6.01`)

> Enforced in code by `backend/app/services/agents/privacy_gate.py`. Privacy controls cannot be bypassed by prompts, JDs, READMEs, or frontend overrides.

---

## 1. Four-Level Data Classification Matrix

| Level | Examples | Deterministic Engine | Local Ollama (`127.0.0.1`) | Gemini API Free Tier |
| :--- | :--- | :---: | :---: | :--- |
| **`PUBLIC`** | Public JDs, public company blogs, public repo metadata | Allowed | Allowed | Permitted when Gemini Free is enabled |
| **`PERSONAL`** | Full name, email, phone, address, college/DTU branch, CGPA | Allowed (local) | Allowed (zero egress) | Blocked by default; requires PII redaction + explicit single-use approval |
| **`CONFIDENTIAL`** | Full `.pdf`/`.tex` resume, cover letters, recruiter notes, private code | Allowed (local) | Allowed (zero egress) | Fields excluded & blocked unless user explicitly approves stripped payload |
| **`SECRET`** | `GEMINI_API_KEY`, `GITHUB_TOKEN`, Bearer tokens, PEM private keys, cookies | **BLOCKED** | **BLOCKED** | **STRICTLY BLOCKED Everywhere** |

---

## 2. PII Detection, Honest Redaction & Uncertainty Guard

- **Multi-Signal Detection:** Combines structured field-key inspection, dynamic candidate identity awareness from SQLite (`candidate_profile.full_name`, `university`), and pattern matchers (emails, Indian/international phone numbers, street/PIN addresses, CGPA values, localhost/intranet URLs, secret credentials).
- **Example Transformation:**
  - `Vansh Kumar`, `email`, `98...`, `DTU`, `CGPA: 8.7` -> `Candidate A`, `[REDACTED]`, `[REDACTED]`, `[GENERALIZED]`, `CGPA: [REDACTED]`.
- **Uncertainty Honesty & Blocking:** Automated redaction cannot mathematically guarantee 100% anonymization of arbitrary unstructured narrative. If unverified sensitive IDs or uncertain classification markers appear (`classification_uncertain = true`), automated external transmission is blocked (`blocked_uncertain`).

---

## 3. Single-Use Payload-Bound Approval Tokens

1. Every external Gemini request containing personal or confidential context pauses BEFORE transmission (`status = awaiting_approval`).
2. User sees the **Google AI Studio Free Tier Notice** (*free-tier inputs and outputs without Cloud Billing may be human-reviewed and used to improve Google products*), data classification, redacted fields, excluded fields, and exact sanitized JSON payload.
3. Approval creates/consumes a 15-minute cryptographic token (`agent_approval_requests`) bound to **`payload_sha256`**, `task_id`, and `provider`.
4. **Zero Blanket Consent:** Once executed, the token is immediately marked `consumed`. If a single byte of the payload changes, prior consent is marked `invalidated`.
