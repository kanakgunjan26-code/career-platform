# How to build a crowd first, then earn (zero cost, honest version)

## The rule
Your real asset is **trust**. Students and job seekers are easy to scam, so people leave fast if anything feels like a trick.
So the order is: **useful and free → crowd → trust → then income.** Do not charge or advertise before the crowd exists.

Never do these (they destroy trust and can break the law):
- Charge candidates for jobs, "registration", "priority" or "guaranteed placement".
- Sell or share user data, resumes or phone numbers.
- Show paid listings that look like normal ones. Anything paid must say **Sponsored**.

## Part 1. Build the crowd (months 0 to 6)

### Your hooks (why anyone should join)
1. **Free resume checker and cover letter maker** (website and `/resume`). People love instant feedback. Message: "Check your resume in 30 seconds. Nothing is saved."
2. **Verified exam and deadline info** with official links.
3. **Jobs without scams**: every employer reviewed, no fee jobs.

### Weekly routine (about 1 hour a day)
| Day | Action |
|---|---|
| Mon | Post 3 real jobs or internships from official sources in your Telegram channel |
| Tue | A "resume line fix" post: bad line to better line (use your own examples, not a real person's resume) |
| Wed | Exam or deadline update, after you read the official notice |
| Thu | Answer 5 questions on Quora, Reddit or student groups with a useful answer first, link second |
| Fri | A short video (Shorts or Reels): "3 resume mistakes freshers make" |
| Sat | Message 5 college placement officers or teachers offering a free resume session |
| Sun | Read `/stats` and the reports, fix mistakes, write down the numbers |

### Where the first 1,000 people come from
1. **Colleges and ITIs.** Ask the placement cell for a 30 minute free "resume and scam-safety" session for final-year students. One session can bring 50 to 200 users, all trusting you because the college introduced you. Leave a QR code to the bot.
2. **Telegram and WhatsApp student groups.** Join as a normal member. Help for a week before you ever share your link. Follow the group rules.
3. **Search.** The resume tool page and each exam, skill and job page can rank over months. Submit the sitemap to Google Search Console.
4. **Short videos.** Teach one small thing per video. Put the bot name in your profile, not as spam in comments.
5. **Referral.** Add one line to your channel: "Know a friend who needs this? Forward this message."

### Honest expectations
- First month: 50 to 200 people is normal if you do the routine.
- 1,000 active users in 3 to 6 months is a good result with steady work.
- There is no guarantee. Some weeks nothing grows. Keep the routine and watch which post type works.

## Part 2. When you may start earning
Start only when **all** are true:
- 1,000 or more monthly active bot users, or 5,000 or more monthly website visits
- At least 10 reviewed employers who actively post
- You review employers and jobs within 24 hours
- Top records are verified and the legal pages are reviewed by a lawyer

## Part 3. Ways to earn (best first for this kind of product)

| # | Idea | Who pays | Notes |
|---|---|---|---|
| 1 | **Colleges and training institutes**: resume workshops, a branded page of verified jobs for their students, placement-cell reports (anonymous totals only) | The college | Often the best money for a student audience. One college deal can beat thousands of ad views |
| 2 | **Featured job listings** | Reviewed employers | A job stays on top for 7 days. Mark it **Sponsored**. It still goes through the same scam check. Never charge candidates |
| 3 | **Sponsored institute or course listings** | Verified institutes | Verify the institute first. Label as Sponsored |
| 4 | **Affiliate links** for courses, books or tools | The seller pays you | Only things you would recommend anyway. Say "affiliate link" clearly. Free official option goes first |
| 5 | **Human resume review** (a real person reads it and gives written feedback) | The student, small fixed price | Offer it after the free checker. Promise feedback, never a job |
| 6 | **Employer subscription** for searching consenting candidates | Employers | Needs the legal review first because candidate data is involved |
| 7 | **Channel ads or sponsorships** | Advertisers | Telegram has programs for channel ad revenue, but conditions change, so read Telegram's current rules before planning on it |
| 8 | **Small donations** | Supporters | Fine to add later. Low income |

Do #1 and #2 first. They fit the audience you are building and need no technical change.

## Selling the ad slots (already built)
Slots exist in the bot (`/latest` and job results) and on the website (Jobs page and Resume page). They are always labelled **Sponsored**.
1. Advertiser sends a title (60 characters) and text (140 characters) and a link.
2. You check it follows the rules in `core/ads.py` (no fees, no guaranteed jobs, real business, https link).
3. Agree the price and dates **outside the repo** (a chat or a sheet). `data/sponsors.json` is public, so it holds only the ad text. The validator rejects extra fields.
4. Add the ad to `data/sponsors.json` (see `data/sponsors.example.json`) with `"reviewed": true`, then push. The site updates in minutes. On the bot's computer run `git pull`.
5. Rotation: if two ads share a slot they alternate by day.
6. **Proof for advertisers:** the bot counts anonymous views per ad (`/stats`, keys `ad_view:<id>`). The website does not track visitors, so tell advertisers honestly that website ads have no click numbers. Do not sell "clicks" you cannot measure.
Do not set prices until you have real numbers to show. Ask two or three similar channels what they charge.

## Growth accelerators that are allowed
- **Campus ambassadors:** students who share your link in their college groups get a free certificate or a thank-you post from you.
- **Channel cross-promotion:** swap shoutouts with non-competing student channels.
- **Referral line:** end every channel post with "Forward this to a friend who is job hunting".
- **Search:** one page per question people type, kept accurate.
Do **not** buy followers, use fake accounts or mass-add people. Telegram removes them, the numbers are fake, advertisers can tell, and the channel can be banned.

## Part 4. Before you take any money
- Talk to a **chartered accountant** (CA) about business registration, GST and income tax. The rules depend on your income.
- Take payments only through a regular payment provider and give a receipt.
- Have the lawyer check: employer terms, candidate consent, sponsored label wording, and whether charging employers makes you a recruitment agency under local law.
- Keep a simple sheet: date, who paid, what for, amount.

## Part 5. Your first 30 days
1. Week 1: go live (see `GO_LIVE.md`), verify the top 10 records, add 10 real jobs.
2. Week 2: open a public Telegram channel. Post daily. Ask 10 friends to try `/resume` and tell you what confused them.
3. Week 3: contact 10 colleges or ITIs. Run one free session.
4. Week 4: read `/stats`. Double down on the one thing that brought most people. Write down your numbers.
Do not think about money before month 3.
