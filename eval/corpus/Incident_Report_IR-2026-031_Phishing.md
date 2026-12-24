# Security Incident Report IR-2026-031

- Incident type: Credential phishing and attempted payment fraud
- Date of incident: 26 November 2026
- Severity: High
- Report author: Oh Seungmin, Information Security Team Lead
- Report date: 30 November 2026

## Summary

An employee in the Finance and Accounting Team entered her credentials on a fake login page after receiving a phishing email that impersonated our cloud vendor, Kestrel Cloud. The attacker used the stolen credentials to read her mailbox and to send a fraudulent payment request to the CFO. The request was rejected, and no money was lost.

## Timeline (all times KST, 26 November 2026)

| Time | Event |
|---|---|
| 09:38 | Phishing email arrives from a lookalike domain, with the subject "Updated remittance details – Invoice KC-88213" |
| 09:42 | Cheon Yujin clicks the link and enters her user name and password |
| 09:47 | Attacker signs in to the mailbox through the legacy IMAP protocol from an overseas IP address |
| 09:55 | Attacker creates a rule forwarding incoming mail to an external address |
| 10:02 | Attacker sends an email from the mailbox to CFO Moon Taekyung asking for USD 48,200 to be paid to a new bank account |
| 10:15 | The security monitoring system raises an "impossible travel" alert |
| 10:20 | Cheon Yujin, having become suspicious, reports the email to the security team by phone |
| 10:31 | The account is locked and all sessions are revoked |
| 11:05 | The forwarding rule is found and removed |
| 13:30 | The CFO, who had phoned Kestrel's account director to verify the request, confirms that it was fraudulent and that no payment was made |

## Impact

One mailbox was under the attacker's control for 49 minutes. A total of 214 emails could have been read, three of which contained customer invoices. A review found no evidence that personal data was taken. There was no financial loss.

## Root cause

Multi-factor authentication is required on all systems, but the legacy IMAP protocol had been left enabled on finance mailboxes as an exception so that an invoice scanner could deliver scans by email. IMAP sign-ins do not go through multi-factor authentication. In addition, the lookalike sender domain was not on the mail gateway's block list.

## What went well

The employee reported the incident 38 minutes after clicking the link, within the one-hour limit in the Information Security Policy. The CFO followed the callback procedure for changes to bank details, which stopped the fraudulent payment.

## Corrective actions

| Action | Owner | Due |
|---|---|---|
| Disable legacy mail protocols on all mailboxes | Chae Seowoo | 15 December 2026 |
| Add lookalike-domain detection to the mail gateway | Oh Seungmin | 11 December 2026 |
| Move the invoice scanner to an authenticated upload service | Chae Seowoo | 15 December 2026 |
| Hold a post-incident review meeting with Finance and HR | Oh Seungmin | 8 December 2026 |

## Regulatory assessment

On 27 November the security lead and outside counsel concluded that the incident does not need to be reported to the authorities, because no leak of personal data was confirmed.
