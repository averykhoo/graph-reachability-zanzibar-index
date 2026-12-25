import json
v=dict(
 pgw='52 equal; 3,071 writes, 336 rolled back, 11,600 changed pairs', race='50, 56, 69 and 89', par='582 rows written by the writer meanwhile, up to 1,244 ids skipped inside a build', reb='5 of 5', emp='64',
 jb='702 to 808', jpb='491 to 496 + 416 to 421', jm='854', jpm='605', jc='0.60 to 0.97', jpc='0.98 to 1.06 + 0.53 to 0.56', jr='1.5 to 2.0', jpr='1.7 to 2.1',
 jl='909,916; 1,590 to 1,987', jpl='900,934; 1,373 + 1,715', jp0='0.2 + 0.7 to 2.0', jrep='1,002; 20 to 36', jprep='992; 11 + 23', jw='1.0 (54)', jpw='1.7 (81)',
 wr="""| new issue: its project (it also opens a chunk: the dear case) | 4,980 | 1,682,496 and 1,143,032 | 287,944 and 800,048 |
| new issue: its reporter | 7 | 2,528 and 3,880 | 7,744 and 1,872 |
| new issue: its assignee | 6 | 2,192 and 3,120 | 6,912 and 1,568 |
| a person joins a group | 310 | 105,000 and 135,264 | 25,640 and **139,192** |
| a group loses its role | 54 | 3,064 and **11,944** | 18,032 and 10,656 |

All ten writes together: 2.14 MB on today's rows and 2.25 MB on the sets, 196 and 220 ms of CPU (client and server), 24 to 47 ms of client CPU for the issue's project on either side. The first version logged 0.26 times today's bytes on
the same ten: its new issue did not open a chunk (217,864 bytes) and it had no `zanzibar_reach_where`. One issue in about 195 opens a chunk; the average is in the next line.
""",
 k2="**Red for two writes of ten, in log bytes:** a person leaving a group (5.4 times today's bytes) and a group losing its role (3.9 times, 12 KB against 3 KB; new with `zanzibar_reach_where`, 1.8 times before). There and back they cost 2.1 and 1.1 times, all ten writes together 1.05 times in log and 1.12 in CPU, no single write over 3 times in CPU. Today's deletes also leave index work to vacuum that this does not count. The remedy named in the rule would not help: the bytes of the first are in the per-object table",
 k4="""| 4. a check over 1 ms of CPU | **Red as worded on PostgreSQL, and it stays red** (1.5 to 1.6 ms Jira, 1.4 to 2.3 Confluence, client and server), green on SQLite. **Going on is a PROVISIONAL call; the owner decides.** The case for it: the owner wrote "about 1 ms is fine" and that it may be slower than today, and this is not slower than today: the same shipped code on one PostgreSQL store takes 0.77 + 0.25 ms on today's rows and 0.61 + 0.20 on the sets (Jira at f=0.003), 2.02 + 0.68 and 1.50 + 0.55 (Confluence at f=0.05); before, only stores of f=0.00005 and 0.001 had been compared. At full size today's rows cannot be built, so there the comparison is REASONED. The count of statements is the same at every size (3.7 and 4.6), and the one on pairs is 0.03 to 0.05 ms of the total. The rest is the shipped read path: names to ids, residues, one round trip each. Getting it under 1 ms means fewer statements there, a separate job on either form |""")
json.dump(v,open('vals.json','w'))
