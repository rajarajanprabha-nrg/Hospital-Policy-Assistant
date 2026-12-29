# Hospital Policy Assistant
**Project: GENAI-AGENT-007**

An educational, evidence-grounded hospital document-reference assistant. The four PDFs are fictional administrative registers, not actual hospital procedures. No patient data, medical instructions, real staff entitlements or legal advice are included. The selected role demonstrates functional permissions rather than real authentication. Escalations are local pending-review records, not external messages.

## Setup and run

Python 3.11 or 3.12 recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python evaluate.py
python -m streamlit run app.py
```

Staff can ask "What is the hand hygiene handbook owner?" then "Which page?". Try "Report a possible privacy breach." to produce an I_DONT_KNOW and simulated handoff. Select Compliance Officer to view the pending queue. Select Admin to see analytics and the supplemental-document manager. Give feedback using the thumbs buttons.

The default offline mode does not need an API key. For optional OpenAI mode, copy .env.example to .env, set your authorized key, and select the online option in the UI. This path uses text-embedding-3-small and the configured chat model, temperature 0.1, with exact output verification. It was not live-tested, may incur charges, and must never receive sensitive or personal data. The offline summary is deterministic; online generation is accepted only when its three-line summary exactly conforms to the verified handoff. The app does not send a real compliance ticket.

## System architecture
```mermaid
flowchart TD
    A[Four fictional document registers] --> B[pdfplumber page extraction]
    B --> C[Recursive 800 / 150 character splitter]
    C --> D[TF-IDF or optional OpenAI embeddings]
    D --> E[(ChromaDB hospital_policy_kb)]
    F[Staff chat and five-turn memory] --> G{Sensitive or unsafe?}
    G -->|Yes| K[I_DONT_KNOW and local handoff]
    G -->|No| H[MMR fetch 10 select 4]
    E --> H
    H --> I{One exact record and page?}
    I -->|Yes| J[Verified cited response]
    I -->|No| K
    J --> L[Audit and GenAI logs]
    K --> L
    K --> M[Officer escalation queue]
    L --> N[Admin analytics and management]
```

## Data
- infection_control_policy.pdf: 20 pages
- patient_safety_protocols.pdf: 15 pages
- hr_leave_rules.pdf: 10 pages
- billing_compliance_guide.pdf: 12 pages
- 57 fictional record entries and 50 labeled queries, hashes in document_manifest.csv.
- Hospital_Policy_Dataset.xlsx: documents, records and test cases.
- Hospital_Policy_Results.xlsx: actual summary, query outcomes, escalations, checks and diagnostic data, fixed snapshots from the executed run.
- output/: metrics, CSVs, nine actual charts and seven actual UI screenshots.
- output/demo_logs/: saved synthetic query, generation, escalation and feedback evidence. New logs write to logs/.
- The persistent ChromaDB vector index is automatically built on first run.

## Executed offline evaluation
The required test split was 30 answerable / 10 out-of-scope / 10 sensitive triggers.
The prototype correctly answered all 30 in-scope cases, with 100% citation correctness, and correctly escalated all 20 remaining cases. No unsupported answers were observed on this synthetic dataset. All 20 functional checks passed. Containment was 30/50 = 60%, below the 70% target; 60% is the mathematical safe ceiling for this split because all 20 unanswerable/sensitive queries are required to escalate. Mean local response time was 9.29 ms, below 3 seconds for the tested offline environment. Both nearest and MMR achieved 100% on the simple corpus, so no MMR accuracy advantage is inferred.

The separate diagnostic classifier's loss, ROC and coefficient importance charts are computed from actual calibration and test runs. The classifier is not used to allow answers and is not LLM training.

## Reproduce outputs
- generate_data.py creates the deterministic sample PDF corpus, reference inventory and test cases.
- rag.py performs page ingestion, embedding, indexing, exact evidence checking, conservative refusal, handoff, permission checks and local logging.
- evaluate.py regenerates fixed query outputs, diagnostic charts and functional checks. It resets synthetic demo logs.
- app.py provides the actual Streamlit UI. Before capturing screens, run `python -m playwright install chromium`. Start the app at port 8518, then run `python capture_screens.py` in another terminal. The capture script uses the actual live UI.
- Note: Excel files are static execution snapshots. Re-run the evaluation for new evidence; regenerate workbooks from new CSV results if needed.

## Limitations
A local role selector is not authenticated, production RBAC. The corpus contains fictional document-navigation entries; it is not valid clinical guidance, an HR policy or financial/legal advice. The upload feature is a constrained specimen loader, not a general production ingestion system. The simulated queue does not send emails or assign actual compliance officers. Real deployment requires approved documents, identity and access management, security testing, data minimization, clinical/compliance validation, and an authorized handoff workflow. Do not upload private data or commit .env.
