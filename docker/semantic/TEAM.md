# MVP team ownership

Nine developers: D1-D2 gateway/contracts; D3-D4 Cube models/Neo4j; D5 SQL validation and execution; D6 result validation; D7 shared Opik tracing; D8 workflow integration; D9 technical lead/QA. Assign named developers at team kickoff. Use one feature branch per ticket, review into main-stage only after the infrastructure PR is approved. No direct changes to third-party engines for adapters. Contract changes require gateway and QA review.

Builds: app on main-stage changes to source/dependencies; Cube on its pinned revision or native Docker build changes; Store on its separate pinned revision. Engine revisions are explicit reviewed upgrades, not arbitrary commits in the upstream fork. Engine image tags include source revision and JAI build commit; reuse the previously validated tags until an approved release changes them. Manual builds are restricted to main-stage or the infrastructure feature branch. Do not run unreviewed PR code on the home-server runner.

Regression gate: existing Master/Child workflow exports, benchmark inputs/expected outputs, authentication and tenant tests, migration graph, SQL safety and result validation, runtime smoke checks. A passing contract test or smoke check is not proof of existing workflow parity. Record results before merging. No workflow implementation is included in these contracts.
