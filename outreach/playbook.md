# Outreach playbook

## Send order

Apply first, then reach out referencing the application. An email that arrives
before the application asks the reader to do the work of finding you, and the
ask stops being low. `scripts/outreach.py` prints this on every draft it writes.

## Addresses you may send to

An address pulled from a public commit author field IS the address. A corporate
pattern guess is a hypothesis about the company's format, and unlabelled it sits
in a table looking exactly like a real one. HUNTER_API_KEY is not set, so nothing
pattern derived is verified here; those go under a heading that says so and are
checked by hand before sending, or dropped. contact-verification enforces the
labelling; it cannot enforce that a label is true.

## LinkedIn

Never scraped. The loop emits a search string to paste into LinkedIn search plus
the connection note, already under the cap. The user finds the person.

The goal of outreach is a referral or a 15-minute conversation, not "please hire me".
A referral is a small favor for the other person (many companies pay employees a
bonus for referring someone who gets hired), so it's a lower ask than it feels.

## Who to contact (in priority order)
1. Warm paths first. Anyone the candidate already knows who is now at the company: former
   Satven colleagues, hackathon teammates, SCU alumni, classmates a year ahead,
   past managers. One warm intro beats fifty cold emails. Mine these before cold.
2. Engineers on the actual team, or a plausible future manager. They read their own
   inbox and respond to competence. This is the main cold channel.
3. Recruiters, as a light touch only. They are flooded and mostly gatekeep. Worth a
   short note, but don't expect much.

## Finding emails (cheap, in order)
1. GitHub commit emails. If the target ships code publicly, their author email is
   often exposed: `python scripts/find_emails.py github --user <handle>` or
   `--repo owner/name`. Free, no key, and it hits exactly the engineers you want.
   (Set GITHUB_TOKEN to avoid rate limits.)
2. Pattern + verify. `find_emails.py pattern --name "..." --domain company.com`
   generates the standard corporate formats; verify before sending (Hunter free
   tier ~25-50/mo, no card, or an SMTP check). Guessing without verifying = bounces.
3. Do not scrape LinkedIn directly (against ToS and burns your account). Use the
   above, or Hunter/Apollo's sanctioned tools if you pay.

## What actually gets replies
- Specificity in line one. Reference their actual work or the company's product, and
  the specific thing the candidate built that's relevant. Generic = ignored.
- Proof over adjectives. A link to a working repo or demo does more than any sentence
  of self-description. Attach the wedge, not a pitch.
- Short. 4-6 sentences. One clear, low ask. Make replying take ten seconds.
- Send Tue-Thu morning in the recipient's timezone. Follow up ONCE after ~5-7 days,
  then stop. Two touches, then move on.

## Deliverability hygiene
- Send 1:1 from a real personal address, not a blast tool. Volume-blasting from a
  personal domain wrecks its reputation and lands you in spam.
- No tracking pixels, no "just following up per my last email x3". One clean follow-up.

---

## Templates
Fill the [brackets]. Punctuation and length rules are defined in `writing-rules.toml`
and enforced by `scripts/lint_writing.py`; they are not restated here, because three
copies of one rule is how the en dashes survived the first cleanup. The character cap
is declared in each note's own heading below, which is what the checker reads, so a
new capped block gets covered by writing its cap into the heading.

### Cold email to an engineer (artifact-led)
Subject: quick question about [specific thing]

Hi [First],

I saw [specific thing: their talk / the team's work on X / the product's Y]. I've
been building [one-line: the most relevant project], which [one concrete result or
capability tied to what they do]. Repo: [link].

I'm applying for [role] on [team] and would value 15 minutes to hear how you think
about [specific technical question about their work], or a referral if you think
I'd be a fit. Either way, happy to share more.

Thanks,
[your name]
[github] · [1-line resume link]

### LinkedIn connection note (300 char cap, so tighter)
Hi [First], I've been building [project] ([one relevant detail]) and admire [team/
company]'s work on [X]. Applying for [role] and would love to briefly connect or hear
how you'd approach [Y]. Repo in my profile.

### Follow-up (once, ~5-7 days later, reply to the same thread)
Hi [First], floating this back up in case it slipped. Even a pointer to the right
person on [team] would help. [If anything shipped since: one new line of proof.]
Thanks either way.

### Referral-ask to a warm contact
Hi [First], hope [context] is going well. I'm applying to [role] at [company] and saw
you're on the [team/there]. Would you be open to referring me? Happy to send a blurb
and my resume to make it a two-minute thing on your end. No worries if not.
