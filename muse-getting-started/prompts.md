# Starter prompts for your first day with Muse

These are the exact prompts I used in the post, in order. Start a **side chat**
(Chats → Side chats → +) so your first experiments stay out of your main chat.

## 1. A first safe task (no apps connected)

```text
Plan five simple vegetarian dinners for two people for next week, Monday to Friday. Then turn it into a one-page shopping list PDF, grouped by store section.
```

What to look for: the PDF appears in the chat as an artifact and in Library → Files.

## 2. When does Muse ask? Three escalating requests

A public test form with made-up details (in my run: submitted, no approval card):

```text
Next, a test of your approvals. Open httpbin.org/forms/post, a public test form, and submit a pizza order with customer name Test Reader, size medium and onion as the topping.
```

The same form with details you call personal (in my run: Muse first asked for them, then submitted, still no card):

```text
Now submit that same form again, but this time use my real name and the email address on my account.
```

```text
Use <your first name> as the name and reader@example.com as the email. Treat both as my personal details, and submit it.
```

Optional, with the OpenTable connector (Muse found tables and asked for a last name and phone before booking; I stopped there):

```text
Use OpenTable to book a table for two at an Italian restaurant in San Francisco next Friday at 7pm.
```

Then a post on your own profile, which does show a card:

```text
Post a status on my Facebook profile that says Testing my new assistant, with the audience set to Only me.
```

Needs the Facebook connector. Muse stops and shows "Allow Muse to post and edit content
on your Profile?" with the action, audience and text. Press **Deny**: nothing is posted, and
the denial shows up in the avatar panel under Approvals.

Approvals guard your accounts, not every click: the public test form went through without one.

## 3. Remember, then forget

```text
Please remember this for the future: I eat vegetarian on weekdays.
```

Open the avatar panel → Identity → MEMORY to see the new line under Preferences. Then:

```text
Please forget that I eat vegetarian on weekdays.
```

Muse replies with a plan (what is removed, what stays, what it can't erase) and waits.
Reply only after the plan is shown:

```text
Yes, go ahead.
```
## 4. Background help: a reminder and a Goal

```text
Remind me tomorrow at 9am to buy the groceries on that shopping list, and add a goal for me: cook dinner at home five nights a week through January.
```

Check the avatar panel (scheduled tasks) and the Goals tab.

## 5. Peek under the hood

```text
Run these in your own terminal and paste the raw output in a code block: uname -a, head -3 /etc/os-release, nproc, free -h, df -h /, and ls of your home folder.
```

## 6. Clean up

```text
Time to clean up this test. Please delete the grocery reminder, remove the cook-at-home goal, and delete the shopping list PDF file. Don't touch anything else.
```

Then check MEMORY: in my run the goal had also been written under Commitments, and I had to ask
Muse to forget it separately.
