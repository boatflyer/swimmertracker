# Transactional Email

Last updated: 2026-08-01

The application sends club-branded HTML and plain-text email through Resend. Both current messages use the same visual system as the website: warm paper background, ink text, rust accent, a single primary action, and a plain fallback URL.

## Configuration

```bash
RESEND_API_KEY=...
SWIMRESULTS_FROM_EMAIL=noreply@example.invalid
```

Verify the sender domain in Resend and publish its SPF/DKIM records. Without `RESEND_API_KEY`, the application logs a warning and safely skips the send.

## Verification email

- Sent after a successful coach signup.
- Uses a random token; only its SHA-256 hash is stored.
- Expires after 24 hours and can be consumed once.
- Is bound to the club in the link.
- Grants read-only sign-in access after verification.
- Makes the signup visible in the club administrator's approval queue.

## Password-reset email

- Requested from **Forgot password?** on a club's sign-in page.
- The response is the same for existing, unknown, and unverified accounts so the form does not disclose membership.
- Only active or email-verified accounts receive a message.
- A newer request invalidates an older unused reset for the same account.
- The one-time link expires after one hour and is bound to the club.
- A successful reset consumes all unused reset tokens for the account.
- Reset-token paths are redacted in request and audit logs.

Default limits are 5 reset requests/hour and 20 reset-token views or submissions/hour per resolved client IP.

## Delivery troubleshooting

1. Check `journalctl --user -u swimresults-web.service` for Resend errors.
2. Confirm `RESEND_API_KEY` is visible to the user service, normally through `~/.config/swimresults.env`.
3. Confirm the From address uses a verified domain.
4. Check the recipient's spam folder and the Resend delivery event.
5. Keep links on the public HTTPS hostname; links generated from a local or SSH-forwarded request will use that request host.

---

# Project Outreach Archive

The material below is retained as historical grant and coach correspondence. It is not runtime email configuration.

Albert,

This is genius - seriously. This would make my job and other coaches jobs 100% easier. I love the mockup and would utilize something like this all the time. I have to give credit where credit is due and mention that the data spreadsheet was actually something Coach Rob introduced to me. I have copied him in as he's very interested in your demo as well. Let me know if there's anything we can do to help you and Isaac or any letters we can write to help you receive that grant. 

Best,
Coach Annie (and Coach Rob)

On Apr 1, 2026, at 4:01 PM, Albert Li <owner@example.invalid> wrote:

Dear Coach Annie,

I'm Albert Li, a current 8th grader, former swimmer at FMC, and Isaac Li's brother.

Our family has found your results spreadsheet very useful, and I can tell how much work and attention to detail goes into it. I wanted to help by building something that maintains the same spreadsheet-style view, while automating the repetitive work of updating times and colors.

I made a demo app based on the structure you already use. It pulls results by itself, organizes them in a similar way, and color-codes them automatically. Since it's automated, it works for the entire club as well.

Here’s the demo:
https://fmc-swim-tracker--albertli8848.replit.app/spreadsheet

It’s still a work in progress, but I’d really love your feedback. I’m mainly trying to figure out whether something like this would actually be helpful for you, and what would make it most useful in practice.

Isaac and I also working on this as a community project, and there may be a school district kids grant that could help support it if we decide to keep going.
Sincerely,
Albert Li (Isaac Li's brother)

## Drafted Reply
Hi Coach Annie and Coach Rob,

Thank you both so much for the encouragement and feedback. I’m really glad the demo looks like something that would be useful for you.

I wanted to ask what source you currently use for results data. Right now I am using Swimcloud, but it can be slow and sometimes misses things like intrasquad meet results. Do you use the GoMotion app or Hy-Tek Meet Manager as a source? If so, I’d like to adapt my app to match what you already use.

Since you said this is something you would want to use, Isaac and I are moving forward with the KIDS Grant application. Would you both be comfortable with me listing your names as the adult sponsors for the project?

I attached the grant details, and here is the link as well:
https://d181foundation.org/kids-grants

Thank you again!

Best,
Albert and Isaac

## KIDS Grant Draft

Our project is to build a swim-results tracking app for local youth swim teams. Two teams that have shown interest in using it are FMC and RISE, which are competitive swim teams for children and teenagers like us. Together, these programs serve more than 500 swimmers and their families.

The main activity of the project is creating and improving a web app that automatically collects meet results, organizes them in one place, and displays them in a simple spreadsheet-style format. In competitive swimming, coaches often need to track each swimmer’s best times, recent improvements, and whether they have met certain qualifying times for higher-level meets. Right now, much of that work is often done by hand in spreadsheets, which takes time and can lead to mistakes.

The purpose of this project is to replace that repetitive manual work with automation. Instead of coaches having to search for results, enter times one swimmer at a time, update colors or labels, and compare times against qualifying standards manually, the app can do those tasks automatically and keep the information updated in one place. This would save coaches a significant amount of time, improve accuracy, and allow them to focus more on coaching and athlete development.

The people who would benefit from this project are the coaches, swimmers, and families in these swim programs. Coaches would have a faster and more reliable way to manage swimmer data. Swimmers and parents would have an easier way to see progress over the season, including personal-best times and whether a swimmer is getting closer to qualifying for championship-level meets.

## Shorter Version

Our project is to build a swim-results tracking app for local youth swim teams. FMC and RISE, two competitive swim teams for children and teenagers like us, have both shown interest in using it, and together they serve more than 500 swimmers. The app would automatically gather meet results and organize them in a spreadsheet-style format, replacing time-consuming manual spreadsheet work for coaches. This would save time, improve accuracy, and help swimmers and families more easily follow progress, personal-best times, and qualifying times for larger swim meets.

## Estimated Budget Draft

Recommended budget to put on the form:

- AI development assistance for coding, debugging, and testing: $40
- Public web hosting for the app: $50
- Persistent cloud storage for the results database: $3
- Custom domain name for easier public access: $11

Estimated subtotal before tax: $104

Estimated total including local tax: $112.32

Suggested wording:

AI development assistance: $40 for 2 months of Claude Code. As an 8th grade student building the project, I use AI tools as a development resource for coding help, debugging, testing support, and documentation while creating and improving the app.

Public web hosting for the project web app: $50. This would help provide reliable hosting and better performance for a web app that may be used by two swim teams and more than 500 swimmers and family members.

Persistent cloud storage for the results database: $3. This would support storing swimmer results and keeping the app data available reliably.

Custom domain name: $11 for one year. This would provide a simple public link for the project.

Estimated subtotal before tax: $104.

Estimated total including local tax: $112.32.

## Budget Notes

- The app itself does not rely on AI for its main function, but AI tools are a helpful development resource for me as an 8th grade student building, debugging, and improving the software.
- Because the project may serve both FMC and RISE, the hosting needs to be sturdy enough for regular family use across more than 500 swimmers.
- The Monday morning sync can likely run through a low-cost or included scheduler, so the biggest budget priority is reliable hosting rather than expensive compute.
- The tax-inclusive total uses an approximate 8% local sales-tax estimate for budgeting purposes. Actual tax may vary depending on vendor and billing address.
- Replit is convenient for demos, but its current paid plan pricing is much higher, so it is not a good main budget for a $150 grant.
