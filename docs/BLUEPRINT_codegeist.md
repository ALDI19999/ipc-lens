# Blueprint #1 Codegeist — Context Triage (Apps for Business Teams)
Konsep terkunci: Cross-Functional Work Intake, Dependency & Escalation Triage.
Satu submission, target 1st Business Teams $15.000 + bonus MCP $1.500 = $16.500.
## Permukaan
- jira:issuePanel Custom UI React: konteks intake, dependency, eskalasi, Team Capacity & Delegation Candidate + Reassign berkonfirmasi.
- rovo:mcp: 5 tool triage yang sama (bonus utama Best App with Atlassian MCP).
- Teamwork Graph read-only: goal/project/user/team/komentar; write lewat Jira REST (link/label/prioritas).
- Skor: Urgency & Business Impact berbobot eksplisit, Bottleneck Flag terpisah, unit test keduanya.
- Dataset demo BIZOPS bisnis, bukan data kode/PR.
## Jadwal build 100% sebelum 20 Des
- 10 Des: akun/token Boy (HITL), forge create, manifest, panel kosong terinstall di site uji.
- 11-13 Des: panel inti + skor + dataset BIZOPS + tes.
- 14-15 Des: rovo:mcp 5 tool + skill.md bukti bonus; QNX poles paralel jendela sama.
- 16-18 Des: TWG read, Reassign, polish design 20% rubrik; freeze fitur 18 Des.
- 19-20 Des: build 100%, install link juri diuji bersih, testing instructions wording resmi.
- 21-22 Des: video <5 menit, Devpost submit target 21 Des, buffer ke deadline 23 Des 03:00 WIB.
## Risiko jujur
Peluang podium Business Teams ±5-8%, #1 ±2-3%, bonus MCP ±20-30% (bedah live 4 Des). Bukan item 90%; jalur menang = bonus MCP + presentasi sempurna.
Rollback: b6a8554 (context-triage).
