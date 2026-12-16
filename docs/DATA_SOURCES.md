# Where to find data (free, legal, and checkable)

Rule: **link to the official source; do not copy it.** Public is not the same as free to republish.
Record why you may use a source before adding it. Verify everything against the owner's own page.

## Exams, admissions, regulators (India)
| Need | Official source | How to use it |
|---|---|---|
| Exam notices, syllabus, dates | The conducting body's site (NTA, IIT/IIM organisers, university sites, CLAT consortium, etc.) | Read the current notice by hand; add the link; run `mark_verified.py` |
| Recognised universities and colleges | UGC (ugc.gov.in), AICTE (aicte-india.org), NCISM/NMC and other councils | Link-out checks only. Check whether a bulk dataset is offered under an open licence before importing |
| Institution outcomes | NIRF (nirfindia.org) | Cite the ranking source and year |
| Open school routes | NIOS (nios.ac.in) | Link-out |
| Scholarships | National Scholarship Portal (scholarships.gov.in); state portals; university pages | Link-out, with "check eligibility" wording |
| Education loans | Vidya Lakshmi portal (vidyalakshmi.co.in) and bank pages | Link-out. Never take applications |
| Open government datasets | data.gov.in (check each dataset's licence) | Good for statistics and directories |

## Skills and careers
| Need | Source | Notes |
|---|---|---|
| Occupation and skill vocabularies | **O\*NET** (onetcenter.org, database downloads), **ESCO** (esco.ec.europa.eu, free downloads) | Both permit reuse with attribution. Check current licence text. Use them as the common taxonomy for matching later |
| Indian skill frameworks | NCVET / NSQF, Skill India Digital Hub, NSDC, Apprenticeship India | Link-out and map trades to levels |
| Free courses | Provider pages: freeCodeCamp, CS50, NPTEL/SWAYAM, Microsoft Learn, Khan Academy, language institutes | Link only. Record cost, language, certificate terms and the date you checked |

## Study abroad
| Need | Source |
|---|---|
| Country study portals | EducationUSA, Education UK, EduCanada, DAAD, Study in Finland, Study in Japan, Campus China, Study in Taiwan |
| Visas and permits | Only the destination government's immigration or foreign-ministry pages |
| University lists | Wikidata (CC0) and university-domain lists on GitHub for names and websites; programme details from the university's own pages |
| Language tests | The test owners (IELTS, ETS, Pearson, JLPT, HSK, Goethe-Institut) |

## Jobs
| Source | Allowed use |
|---|---|
| Government portals (NCS, Apprenticeship India, Skill India Digital Hub, eMigrate) | Link-out |
| Employer career pages | Link-out, or ingest through the employer's public job-board API (Greenhouse, Lever) when it is meant for embedding. `tools/ingest_jobs.py` does this with a recorded permission and an expiry lifecycle |
| Employer submissions | Ask employers to email you listings with permission to show them. Verify the employer's domain |
| **Do not** | Scrape Naukri, LinkedIn, Indeed, social networks, private resumes, phone numbers or emails. It breaks terms and privacy law |

## Keeping data fresh (a human job)
1. Weekly: `python tools/check_links.py --external` (also automated).
2. Each exam cycle: re-read the official notice, update the record, run `mark_verified.py`.
3. Monthly: pick the 10 most viewed records from `/stats` and re-verify them.
4. After every user report: check the source, fix it, reply if they gave contact details.
