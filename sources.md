# Sources (gathered 2026-12-08)

## Official rules and test data
- Rev. Proc. 2025-32, tax year 2026 inflation adjustments, updated for the One Big Beautiful Bill Act: https://www.irs.gov/pub/irs-drop/rp-25-32.pdf
- IRS news release on the TY2026 adjustments: https://www.irs.gov/node/151941
- IRS TY2026 Form 1040 e-file test scenarios (index page): https://www.irs.gov/node/164596
  - Scenario 3 (1099-R, Schedules 1, 2, D, E): https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-3-09222026.pdf
  - Scenario 6 (W-2G, Schedule E): https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-6-09222026.pdf
  - Scenarios 12 to 14 and the 1040-NR set are listed on the index page
- IRS Free File Fillable Forms: https://www.irs.gov/e-file-providers/free-file-fillable-forms

## Engines and code
- IRS Fact Graph (maintained; changes from a private repo are pushed to the public one): https://github.com/IRS-Public/fact-graph
- Direct File source (tax year 2024 logic, test scenarios, Chief Counsel-reviewed questions): https://github.com/IRS-Public/direct-file
- Catala language: https://github.com/CatalaLang/catala
- PolicyEngine-US (TY2026 parameters cite Rev. Proc. 2025-32 by page): https://github.com/PolicyEngine/policyengine-us (see PR #6749)
- irs-taxpayer-mcp (open source, local, deterministic; TY2024 to TY2026): https://github.com/dma9527/irs-taxpayer-mcp
- UsTaxes (open source 1040; paper filing only): https://github.com/UsTaxes/UsTaxes
- OpenTaxSolver: https://opentaxsolver.sourceforge.net/
- TaxAct MCP connector (estimates and questions only, no filing): https://taxact.com/taxes-online/taxact-mcp-server

## Evidence on accuracy
- TaxCalcBench (Column Tax, 2025): https://arxiv.org/abs/2507.16126 ; code and data: https://github.com/column-tax/tax-calc-bench
- Law and Order: Tax Law Autoformalization (2026 preprint): https://arxiv.org/pdf/2610.02792
- TaxBench (Columbia DAP Lab, in progress; rule provenance and asking for missing info): https://daplab.cs.columbia.edu/benchmarks/taxbench/
- Catala paper (default logic; formalized part of IRC section 121): https://arxiv.org/abs/2103.03198

## Policy context
- Direct File was suspended in October 2025 and not offered in the 2026 filing season (CRS): https://www.everycrsreport.com/reports/IF13314.html
- States filling the gap; Minnesota's law requires a free federal filing system by Dec. 31, 2026 and asks the state to consider the Direct File code: https://www.route-fifty.com/digital-government/2026/09/state-efforts-fill-void-left-federal-direct-file-are-underway/416234/
- Comparison of two open-source tax microsimulation models (CRS, July 2026): https://www.everycrsreport.com/reports/R49052.html

## Added 2026-12-09 (all in irs_sources/manifest.json with hashes)
- 2026 drafts: Form 1040 instructions (dated Nov 24, 2026), Schedule B and its instructions, Schedules 1 and 3, Schedule D instructions, Forms 1116, 6251, 8960, 8995 instructions
- Forms 1099-INT and 1099-DIV (Rev. January 2024; the "Instructions for Recipient" on the back say where each box goes) and their payer instructions
- Pub. 550 (the irs-dft "draft" is still the 2024 edition; not cited), Pub. 1212
- Layer 2 sources already downloaded: Instructions for 1099-B, 1099-R, 1099-MISC/NEC, Form 8949
- Rev. Proc. 2025-32 section 2.15: OBBBA raises the 1099-NEC/MISC reporting threshold to $2,000 for payments after 2025
