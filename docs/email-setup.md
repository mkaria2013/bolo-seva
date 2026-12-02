# Email setup

Bolo Seva can send the finished form by email, through any SMTP server. With
nothing configured the option does not show and the form is downloaded.

> **Not yet proven against a real mail server.** The SMTP code is tested against a
> stand-in only.

## Settings

Put these in `.env` (see `.env.example`). Never commit real values.

| Variable | What it is |
|---|---|
| `EMAIL_PROVIDER=smtp` | switches email on |
| `SMTP_HOST` | the mail server |
| `SMTP_PORT` | `587` with STARTTLS (default), `465` with SSL |
| `SMTP_SECURITY` | `starttls` (default), `ssl`, or `none` (only for a local test server) |
| `SMTP_USER`, `SMTP_PASS` | the login, if the server needs one |
| `EMAIL_FROM` | the sender address |
| `EMAIL_FROM_NAME` | the sender name, default "Bolo Seva" |

Email is ready when `EMAIL_PROVIDER=smtp`, `SMTP_HOST` and `EMAIL_FROM` are set.
`GET /api/status` shows it.

## What is sent

One message: a short text in the language of the conversation, and the PDF
attached. The PDF is **encrypted (AES-256)**: the password is the customer's date
of birth as eight digits (day, month, year), or else the last six digits of the
mobile number on the form. The text says which rule applies and never contains
the password. If no password is possible, nothing is sent.

## The address

- At the desk, the helper types the address; it is shown letter by letter and
  must be agreed to before anything is sent.
- In the conversation, the customer may say it ("ramesh dot patel at the rate
  gmail dot com") or type it. It is read back letter by letter for a yes. If the
  words do not give a usable address, the agent asks for it to be typed.
- The address is kept only until the message is sent. The delivery record holds
  it masked (`r***@gmail.com`).

## So the message does not land in spam

Send from a domain you control and set up SPF and DKIM for it with your mail
provider. A free mailbox used as the sender is often treated as spam when it
sends an encrypted attachment.
