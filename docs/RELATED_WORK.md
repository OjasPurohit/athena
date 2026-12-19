# Prior work and research gaps • 18 December 2026

**Candidate contribution.** Evaluate how much early, campaign-aware ranking helps an analyst operating under a fixed daily cap. Report missed sessions, queue churn, resource cost and negative results. Each component has precedents. This review establishes no priority claim.

This targeted search covered arXiv, institutional repositories, publisher records, author PDFs, Zenodo and project documentation. Searches combined Cowrie and SSH with Isolation Forest, autoencoder, supervised classification, HDBSCAN, Levenshtein commands, credential similarity, HASSH, campaign graphs, ATT&CK and dataset licence. Separate searches covered streaming detectors, EVT, adaptive conformal inference, alert budgets and early time-series classification. Evidence is at abstract or repository-description level unless noted. Confidence concerns the identified precedent. Open questions are proposals.

| Area | What exists and is already demonstrated | What remains to test here | Confidence |
|---|---|---|---|
| Session detection | Supervised Cowrie classification [A], outlier ranking [B], command clustering [C] and implementation examples of forest and optional autoencoder scoring [D] | Whether timing and credential features add value after holding out campaigns and removing legacy score overrides | High for methods, limited for comparable benchmarks |
| Streaming | Half-space trees, randomized subspaces, evolving-feature projections and online isolation [E–H] | Memory and rank stability when prefixes repeatedly update the same session | High |
| Thresholds | EVT tail thresholds, adaptive coverage and budget-aware IDS evaluation [I–K] | Whether adaptive admission improves daily recall under bursty drift. Long-run coverage cannot enforce a per-day count. | High for precedents, medium for transfer |
| Campaigns | Username-set overlap [B], SSH implementation fingerprints [L], embedded commands, HDBSCAN and artifact graph communities [C] | Compare order-aware sketches with unordered sets and exact edit distance on normalized command sequences. Shared software cannot prove shared identity. Direct command-edit-distance precedent was inconclusive in this search. | Medium |
| Early decisions | TEASER studies when to classify partial sequences [M] | Compare first admission and later reversals under competition for queue slots | High for early classification, medium for SSH transfer |
| Commands | Sequence representations [C] and command-to-ATT&CK retrieval plus session classification [N] | Test sequence surprisal, abstention on ambiguous commands and stage reliability against independent review | Medium |
| Data | Multi-site Cowrie data [O], a specialized honeynet [P] and restricted proxy-mode records [Q] | Check timing fidelity, missing commands, label availability and licence compatibility before external validation | High for O metadata, limited for reuse elsewhere |

## Source register

- A. F. A. Kadram, M. Faisal, R. Rezkiawan, A. A. Rahman, A. M. Syamsuri and M. S. S. Kuba (2026). [A Hybrid Random Forest–Support Vector Machine Model for Classifying Cyberattacks Using SSH Honeypot Log Data](https://doi.org/10.15408/aism.v9i2.51928). Reconstructs Cowrie sessions for supervised classification.
- B. G. Abdollahi, H. Asadi and R. Ricci (2026). [NOD: Uncovering Intense Attackers’ Behavior Through Nested Outlier Detection From SSH Logs](https://www.flux.utah.edu/paper/abdollahi-prism26/paper.pdfa.pdf). Ranks unusual SSH sources and examines overlap in usernames.
- C. S. Afzal, F. A. Khan, A. Gebrehiwot and F. M. Lauria (2026). [Two-View Honeypot Framework for Behavioral Analysis of Consumer IoT Attack Campaigns](https://doi.org/10.1109/ICCE67443.2026.11449826). Separates command behavior clustering from infrastructure communities. Closest campaign comparator.
- D. Eshaa27 (undated, reviewed 2026). [IoT Device Fleet Intrusion Detection](https://github.com/Eshaa27/IoT-Device-Fleet-Intrusion-Detection). Implementation description mentions isolation and optional neural scoring. No performance claims adopted.
- E. S. C. Tan, K. M. Ting and F. T. Liu (2011). [Fast Anomaly Detection for Streaming Data](https://doi.org/10.5591/978-1-57735-516-8/IJCAI11-254). Updates masses on fixed random half-space trees.
- F. S. Sathe and C. C. Aggarwal (2016). [Subspace Outlier Detection in Linear Time with Randomized Hashing](https://saketsathe.net/downloads/rshash.pdf). RS-Hash estimates rarity in random subspaces.
- G. E. Manzoor, H. Lamba and L. Akoglu (2018). [xStream: Outlier Detection in Feature-Evolving Data Streams](https://www.andrew.cmu.edu/user/lakoglu/pubs/18-kdd-xstream.pdf). Uses multiscale density estimates under changing feature spaces.
- H. F. Leveni, G. W. Cassales, B. Pfahringer, A. Bifet and G. Boracchi (2025 preprint). [Online Isolation Forest](https://arxiv.org/abs/2505.09593). Adapts isolation to evolving observations.
- I. A. Siffer, P.-A. Fouque, A. Termier and C. Largouët (2017). [Anomaly Detection in Streams with Extreme Value Theory](https://www.amossys.fr/wp-content/uploads/anomaly-detection-with-evt-1.pdf). Fits extreme-tail thresholds using a risk parameter.
- J. I. Gibbs and E. Candès (2021). [Adaptive Conformal Inference Under Distribution Shift](https://arxiv.org/abs/2106.00170). Adapts prediction sets to target long-run coverage.
- K. T. Axelson and L. O. Nweke (2026). [Alert-Budget-Aware Assessment Workflow for Evaluating Unsupervised IDS in IEC 61850 Smart-Grid Communication](https://www.researchgate.net/publication/411039198_Alert-Budget-Aware_Assessment_Workflow_for_Evaluating_Unsupervised_IDS_in_IEC_61850_Smart-Grid_Communication). Makes operational alert burden explicit in a different domain.
- L. B. Reardon (2018). [Open Sourcing HASSH](https://engineering.salesforce.com/open-sourcing-hassh-abed3ae5044c/). Describes fingerprinting SSH implementations from negotiation metadata.
- M. P. Schäfer and U. Leser (2019). [TEASER: Early and Accurate Time Series Classification](https://arxiv.org/abs/1908.03405). Studies accuracy versus waiting for additional measurements.
- N. B. Cermáková and B. Kütük (2026). [Automated ATT&CK Mapping and Adversary Classification in SSH Honeypot Sessions](https://projekter.aau.dk/automated-attampck-mapping-and-adversary-classification-in-ssh-honeypot-sessions-66476c4b.html). Master's thesis pairing command retrieval with human versus automated session analysis.

## Dataset decisions

- O. U. Sedlar, M. Kren, L. Štefanič Južnič and M. Volk (2020). [CyberLab honeynet dataset](https://zenodo.org/records/3687527). Multi-site Cowrie sessions from Europe and the US. Zenodo lists CC BY 4.0. Preserve attribution, licence link and modification history. Check session grouping before prefix evaluation.
- P. G. M. Makrakis (2025). [Salty Seagull Dataset](https://zenodo.org/records/18088113). VSAT honeynet with anonymized Cowrie JSON. Licence text unverified in retrieved record. Hold reuse.
- Q. Anonymous (2026). [Beyond Bots: Identifying Human-Driven SSH Intrusions in the Wild](https://zenodo.org/records/19610238). Restricted Cowrie proxy data. Licence unverified. Exclude pending permission.

No datasets downloaded or scored. Availability and licensing do not establish ground truth or institutional release approval.

## Methods used in the Phase 3 prototype

- R. S. Hariri, M. Carrasco Kind and R. J. Brunner (2018). [Extended Isolation Forest](https://arxiv.org/abs/1811.02141). The local implementation uses random hyperplane splits. Equivalence to an external package has not been tested.
- S. M. Carletti, M. Terzi and G. A. Susto (2020). [Interpretable Anomaly Detection with DIFFI](https://arxiv.org/abs/2007.11117). This is a reference for depth-based importance. The prototype uses its own depth-weighted log mass reduction along each path.
