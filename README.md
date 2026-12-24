# Purchase approvals

**A purchase request finds its own way to the people who must approve it, and everyone can see who has it.**

[Version française](README.fr.md). A demonstration by [Fastifo](https://fastifo.com): the company Orvane and its people are invented.

![The board: one column per person, and in it the requests waiting for them](docs/en.png)

## What it changes

Approving purchases by e-mail works until a message gets buried or somebody goes on holiday. Here:

- **The right people, in the right order.** The manager first, finance above €500, the director above €5,000 or as soon as the budget would be exceeded.
- **One page says who has it.** Each request sits under the name of the person it is waiting for, with the number of days it has been there.
- **Holidays stop nothing.** While somebody is away, their stand-in decides.
- **The last approval writes the purchase order** and gives it the next number.
- **Everything is kept:** who asked, who decided, when and why. The history cannot be rewritten.

## Try it

You need Python 3.10 or later, and nothing else. On Windows, write `python` instead of `python3`.

```bash
git clone https://github.com/fastifo-team/purchase-approvals.git
cd purchase-approvals
python3 app.py
```

Then open http://127.0.0.1:8000. You are Driss Amrani, manager of the workshop.

1. Open request 0012, wood glue, and approve it: its purchase order is written.
2. Start a new request and change the price: the people who will have to approve it appear as you type.
3. Change person, at the top right, and see the same company through other eyes.

![A request: what is asked, the decision to take, and the way it goes](docs/detail-en.png)

## When things go wrong

| What happens | What the application does |
|---|---|
| Two people decide on the same request at the same second | One decision counts, and the other person is told |
| Somebody would have to approve their own request | Their turn is skipped. If nobody else is left, the request goes to the director |
| The price goes up after an approval | The approvals start again. If it goes down, they stand |
| The request is over the budget | It goes up to the director, whatever the amount |
| Nobody moves | After more than two working days in the same hands it turns red, and `python3 app.py remind` says who to remind |

## In your company

The levels, the amounts and the delays are in one short file, [rules.py](rules.py), written to be read by the person who decides them. We would write yours with you.

Three things are left out, because they depend on what you already use: signing in (in this demonstration you pick who you are), sending the reminders by e-mail, and passing the orders on to your accounting software.

## Inside

Python, with its standard library only.

| File | What it holds |
|---|---|
| [rules.py](rules.py) | Who approves what. No database, no web page |
| [purchases.py](purchases.py) | Requests, decisions, budgets and history, kept in SQLite |
| [app.py](app.py), [pages.py](pages.py), [texts.py](texts.py) | The pages, in English and in French |
| [demo.py](demo.py) | The invented company |
| [web.py](web.py), [i18n.py](i18n.py) | The small base shared by our demonstrations |

`python3 -m unittest` runs the 30 tests. Most of them go through the pages, as a person would.

## Contact

Would something like this help in your company? [Write to us](https://fastifo.com/contact).

© 2026 Fastifo. You may read and run this code to judge our work. For any other use, [ask us](LICENSE).
