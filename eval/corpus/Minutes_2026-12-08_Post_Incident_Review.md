# Post-Incident Review Minutes – IR-2026-031

- Date: 8 December 2026, 14:00–15:10 KST, headquarters meeting room 7B
- Chair: Oh Seungmin (Information Security Team Lead)
- Attendees: Moon Taekyung (CFO), Han Soyun (Head of HR), Chae Seowoo, Cheon Yujin, Seong Minjae
- Minutes: Seong Minjae

## 1. Review of the incident

Oh Seungmin walked through the incident report of 30 November. The detailed review of the mailbox was completed on 4 December and produced no new findings. The meeting agreed that the report is final.

## 2. Status of corrective actions

| Action | Owner | Due | Status on 8 December |
|---|---|---|---|
| Disable legacy mail protocols on all mailboxes | Chae Seowoo | 15 December 2026 | In progress: done on 198 of 231 mailboxes. The remaining 33 are shared and device mailboxes. |
| Add lookalike-domain detection to the mail gateway | Oh Seungmin | 11 December 2026 | In test. Goes live on 10 December. |
| Move the invoice scanner to an authenticated upload service | Chae Seowoo | 15 December 2026 | Upload service is configured. The scanner firmware update is booked for 14 December. |
| Hold a post-incident review meeting with Finance and HR | Oh Seungmin | 8 December 2026 | Done (this meeting). |

## 3. Decisions on follow-up measures

1. Security keys. All staff of the Finance and Accounting Team and all executives will sign in with FIDO2 hardware security keys. Thirty keys will be bought at KRW 58,000 each, KRW 1,740,000 in total, from the IT security budget. The keys will be issued by 29 January 2027, and sign-in with a password and authenticator app will be switched off for these accounts from 1 February 2027.
2. Phishing simulations. The first company-wide phishing simulation will be run on 20 January 2027, and after that there will be one simulation per quarter. Results will be reported to the executive meeting by team, not by individual. An employee who clicks the link in a simulation completes a 20-minute online refresher within 5 business days.
3. Payments. The callback procedure worked and stays as it is. In addition, from 1 January 2027 any first payment above KRW 5,000,000 to a new payee needs a second approver in the Finance Division.
4. Policy. Revision 7 of the Information Security Policy will take effect on 1 January 2027. It removes the possibility of an exception for legacy mail protocols and adds the security key requirement.
5. Refresher session. Oh Seungmin will hold a 40-minute refresher session for the Finance and Accounting Team on 17 December 2026 at 15:00.
6. HR. Han Soyun confirmed that no disciplinary action will be taken, because the employee reported the incident within the one-hour limit.

## 4. Action items

| Action | Owner | Due |
|---|---|---|
| Order 30 FIDO2 security keys | Chae Seowoo | 18 December 2026 |
| Draft Revision 7 of the Information Security Policy | Oh Seungmin | 18 December 2026 |
| Update the finance payment procedure with the second-approver rule | Moon Taekyung | 31 December 2026 |
| Announce the simulation programme to all staff, without giving dates | Han Soyun | 8 January 2027 |

## 5. Next review

The results of the first simulation will be reviewed on 3 February 2027.
