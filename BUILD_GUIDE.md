# Build guide (Antigravity)
Setup: install Node.js LTS, Python, Git, Antigravity. Open the Reconpay folder.
Use Planning mode and read each plan before approving.

## Prompts, one at a time
1. Read AGENTS.md. Plan the app, tables and API routes. No code yet.
2. Set up frontend and backend. Keep AGENTS.md and sample-data.
3. Build database, seed data, shop, price history and control panel.
4. Build tracer and planner with tests; sample-data/demo.json must pass without AI.
5. Build the war room screen on real API data.
6. Add Investigator with evidence verification and cached fallback.
7. Add Auditor, approval, executor, customer notice; test tampered plans and double click.
8. Polish UI and animations. Check phone and projector sizes.
9. Test the whole flow in the browser and fix bugs.
10. Deploy to Vercel with hosted Postgres; list environment variables.

After each: run tests, click through, commit to Git.
From prompt 4 on: also enter your own new product, prices and orders and check the refund by hand.

11. Add domain packs, the Custom pack and CSV upload as in AGENTS.md and DOMAINS.md. Run all tests.
(Do 11 right after prompt 7. In prompt 3, build tables for the Multi-domain design from the start.)

## Schedule
27th night: 1-2. 28th morning: 3-4. Afternoon: 5-7. Evening: 8-10, rehearse, record backup video.

## Team
Dishanth: integration, war room, pitch. Ravindra: Investigator, Auditor.
Pallavi: database, tracer/planner, refunds. Vaishnavi: shop, control panel, notice.

## Demo
Judges scan QR and order -> agent applies tea ticket to tomatoes -> rollback:
"System fixed. Customers aren't." -> investigate -> judge approves -> phones show refunds.

## Be ready to answer
Why not let AI refund? Money needs fixed, testable rules.
Are payments real? No, simulated in the prototype.
What is new? Focus on online sellers and AI agent mistakes, starting from a vague complaint.
