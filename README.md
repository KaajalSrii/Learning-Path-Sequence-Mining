# Learning Path Sequence Mining for Capacity Building

> "Capacity building platforms offer courses in catalogue order, while the sequences that actually lead to completion are never mined."

A research engine that mines ordered module sequences from the Open University Learning Analytics Dataset (OULAD)
and a role-based web application (Learning Path Dashboard) that presents the findings. Techniques: constraint-aware
PrefixSpan, outcome-conditioned lift, course-popularity baseline, K-Means with cluster validity.

## Folder layout
```
lps_project/
  research_engine/        audit/ (Phase 1), config, prefixspan, sequences, popularity, association,
                          clustering, evaluation, recommend, pipeline, run_research
  app/                    Flask application (views_*, security, storage, chatbot, research_store, templates, static)
  tools/                  make_report.py, make_presentation.py (build the submission documents from REAL outputs)
  tests/                  audit, research-engine and application tests
  data/raw/oulad/         PUT THE OULAD CSV FILES HERE (never modified)
  data/processed/         learner-level tables (created by the engine; not served by the app)
  outputs/audit/          Phase 1 audit results      outputs/research/   aggregated results read by the app
  manage.py  run_app.py   Dockerfile  docker-compose.yml  .env.example
```

## Windows setup (PowerShell, from the project folder)
```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked:  Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m pip install --upgrade pip
pip install -r requirements.txt
```
(Command Prompt: `.venv\Scripts\activate.bat`.)

## 1. Run the tests
```powershell
python -m pytest tests -q
```

## 2. Phase 1 audit, then the research engine on the REAL data
Download OULAD from https://analyse.kmi.open.ac.uk/open_dataset and unzip into `data\raw\oulad\`
(needed: `studentInfo.csv`, `studentRegistration.csv`, `courses.csv`; optional: `studentAssessment.csv`, `studentVle.csv`).
```powershell
python research_engine\audit\oulad_audit.py --data-dir data\raw\oulad --out-dir outputs\audit --min-support-count 10
python -m research_engine.run_research --data-dir data\raw\oulad
```
Optional engagement feature (reads the ~450 MB `studentVle.csv`): add `--include-vle`.
The engine reconciles itself with `outputs\audit\audit_summary.json` and prints `ALL MATCH` or the differences.
Expected files in `outputs\research\`: `manifest.json`, `research_summary.json`, `preprocessing_report.json`,
`outcome_definitions.json`, `module_catalogue.csv`, `presentations.csv`, `popularity_baseline.csv`,
`sequences_L2.csv`, `sequences_L3.csv`, `ranked_sequences_L2.csv`, `ranked_sequences_L3.csv`,
`popularity_vs_sequences_L2.csv`, `popularity_vs_sequences_L3.csv`, `evaluation_next_module_L2.csv`,
`evaluation_next_module_L3.csv`, `association_concurrent_pairs.csv`, `cluster_validity.csv`,
`cluster_profiles.csv`, `cluster_distribution.csv`, `duplicate_conflicts.csv`.
Learner-level tables go to `data\processed\`.

## 3. Start the web application
```powershell
python manage.py init-db
python manage.py create-admin --email you@example.com --name "Your Name"      # asks for a password
python run_app.py                                                              # http://127.0.0.1:5000
```
Optional demonstration accounts (clearly labelled DEMO): `python manage.py seed-demo --password "Demo#12345"`.
Students, teachers and institutions register themselves; administrators are created only with `manage.py`.
Check the research link: `python manage.py check-research`.

## 4. Build the report and presentation from your real results
```powershell
python -m pytest tests -q > pytest_output.txt
python -m tools.make_report --research-dir outputs\research --out submission\Project_Report.docx --test-log pytest_output.txt
python -m tools.make_presentation --research-dir outputs\research --out submission\Project_Presentation.pptx
```
Fill in your name and roll number, read every generated sentence and make sure you can defend it.

## Environment variables (see `.env.example`)
`LPS_ENV`, `LPS_SECRET_KEY` (mandatory when `LPS_ENV=production`), `LPS_COOKIE_SECURE`, `LPS_INSTANCE_DIR`,
`LPS_RESEARCH_DIR`, `LPS_MAX_UPLOAD_MB`, `GEMINI_API_KEY`, `GEMINI_MODEL`. PowerShell: `$env:GEMINI_API_KEY = "..."`.
Without `GEMINI_API_KEY` the assistant answers from a built-in FAQ and says so in its header.

## Roles and access (enforced on the backend)
Student, Teacher, Institution, Administrator. Each sees only its own dashboard; direct URLs of other roles return 403.
Research pages (Learning Path Discovery, Sequence Analytics, Learning Path Insights, Research Engine Analytics) all read the
same files in `outputs/research`, which the application can only read, never write.

## Key definitions
Completed = Pass or Distinction. Withdrawn = Withdrawn. Fail is separate. Unknown outcomes are never dropout.
Chronology levels: L0 concurrent, L1 ordered but not separated, L2 scheduled to follow, L3 registered after the earlier
module's scheduled end or formal withdrawal date. Metrics, denominators and safeguards are documented in
`research_engine/sequences.py`; chronology assumptions in `research_engine/audit/oulad_audit.py`.

## Limitations to state in your report
1. OULAD has presentation codes and relative dates only; registration order across presentations cannot be reconstructed.
2. Completion dates are not recorded; L2/L3 are conservative inferences (335 days per two steps, 90 per single step).
3. L3 does not show that the earlier result was known when the learner registered.
4. Four start periods limit sequences to ordered pairs; seven anonymised modules limit the catalogue.
5. Survivorship and left-censoring: only learners who continued, and whose earlier attempts fall inside the window, appear.
6. First-attempt outcome is used for a step; repeats never add steps. Fail is not withdrawal; unknown is not dropout.
7. All results are associations. Platform activity (enrolments, uploads, certificates) never feeds the research results.
8. Platform "completion" means finishing all lessons and assignments of a catalogue entry and is not an Open University outcome;
   treating a platform module as the OULAD module of the same code is a labelling assumption of the prototype.

## Verification statement
Run in the development sandbox: audit tests, research-engine tests (hand-verified metrics, PrefixSpan vs brute force,
mutation-checked), application tests (auth, CSRF, RBAC, uploads, certificates, research integration, chatbot with a mocked
Gemini call, security headers), an end-to-end research run and an application start-up on OULAD-SHAPED SYNTHETIC files.
NOT done in the sandbox: any run on real OULAD data, a live Gemini call, `pip install`, Docker build, pytest itself
(a small equivalent runner was used), and viewing the pages in a real browser. See `README_DEPLOY.md` for deployment.
