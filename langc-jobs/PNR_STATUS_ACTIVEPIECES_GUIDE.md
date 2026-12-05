# Train PNR Status Tracker (Activepieces Cloud, RapidAPI, and Telegram)

This guide rebuilds the single-booking PNR tracker from `PNR_STATUS_AGENT_GUIDE.md` in Activepieces Cloud. The flow checks the PNR once a day at 9:15 AM India Standard Time (IST), sends one Telegram notification for every valid fetch, and records the latest status. A bounded AI agent uses a read-only status glossary tool to add a short explanation.

The agent is included for learning and for natural-language explanations, not for deciding whether the PNR changed. Exact comparison, notification delivery, and saving state remain in the flow so an LLM cannot invent a change, send an alert by itself, or overwrite the saved status.

## What this guide assumes

- You have an Activepieces Cloud account and have checked the current Free plan allowance.
- Your RapidAPI subscription for **IRCTC Indian Railway PNR Status** is active.
- You have an AI model provider available to your Activepieces project. A Groq-compatible model can be used if your Cloud plan exposes compatible provider setup and the selected model supports tool calling.
- You are tracking one booking with internal ID `ticket_01`.
- You want private, one-to-one Telegram notifications to your own chat.
- You are comfortable rebuilding the flow in Activepieces. An n8n workflow JSON export cannot be imported as an Activepieces flow.

### Migration note

This version intentionally changes the notification behavior: every successful daily fetch sends a message, including the first fetch and fetches where the status is unchanged. The message labels the first fetch as an initial check and later fetches as changed or unchanged. The exported n8n workflow JSON inspected during preparation has a conflicting first-run instruction and a different status/berth delimiter from the written guide. Leave Activepieces `last_status` blank to start cleanly; the first successful fetch will now notify and then save the baseline.

Activepieces currently lists a Free Cloud plan with 1,000 credits per month, and says a flow run costs one credit. AI model and tool calls can add usage, and the model provider may charge separately. The daily schedule produces about 30 flow runs in a 30-day month, plus tests; the agent and glossary tool also run on each valid fetch. Check the [current pricing page](https://www.activepieces.com/pricing) and your provider's current terms before relying on these estimates; plans and credit rules can change. If Free credits are exhausted, the current page says runs wait for the next month's credits.

The RapidAPI plan and its request quota are separate from Activepieces credits. Telegram also has its own API limits.

## 1. Workflow overview

The flow fetches once a day, computes the comparison deterministically, and sends one status notification for every valid result:

```text
Schedule (daily at 09:15 Asia/Kolkata)
  -> Tables: Find the ticket_01 record
  -> HTTP: Check PNR through RapidAPI
  -> Router: continue only if API success and current status is valid
  -> Code: label the result initial, unchanged, or changed
  -> AI Agent: use the read-only glossary tool and draft a short explanation
  -> Telegram: send one notification
  -> Tables: save the latest status
```

The saved status contains the first passenger's `currentStatus` and `currentBerthNo`, joined together. A berth change is therefore treated as a status change and can generate a notification.

The first successful fetch sends an initial-status notification, then saves the current result as the baseline. Later successful fetches send either an unchanged or changed notification. If the API request fails, reports `success` other than `true`, or has no current status, do not send a status notification or update the saved status.

The agent receives only the previous/current status strings and the deterministic comparison label. It can look up a status key in a small glossary table, then return a short explanation and whether it found a verified glossary entry. It has no Telegram or table-update tool. The flow always includes a reminder to verify important travel information through an official railway enquiry.

## 2. Confirm the RapidAPI request

1. Open the [RapidAPI listing](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations) and sign in.
2. Confirm the subscription plan, request quota, and billing terms you intend to use.
3. Select **PNR Status** from the endpoint list. The shared listing may initially show **Trains Between Stations**, which is a different operation.
4. Confirm the method is `GET`, the path parameter is `pnrNumber`, and the endpoint is:

   ```text
   https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/{pnrNumber}
   ```

5. Test the request using your own PNR in RapidAPI. Confirm the response contains:
   - `success`
   - `data.passengerList`
   - `data.passengerList[0].currentStatus`
   - `data.passengerList[0].currentBerthNo`
6. Confirm the host shown by RapidAPI is `irctc-indian-railway-pnr-status.p.rapidapi.com`. If the endpoint or response differs, use the values returned by your test and adjust the flow mappings below.

Do not put your PNR or RapidAPI key in this guide, screenshots, or chat. The response contains personal journey information. RapidAPI is a third-party source; verify important travel information using an official railway enquiry.

### Important API-key handling note

The Activepieces generic HTTP action lets you set arbitrary headers. Unlike a dedicated app connection, a custom header value may be stored as part of the flow step configuration and may be visible to people who can edit the flow. Treat access to the project as access to the RapidAPI key. Do not share the flow or project, and do not include the key in a workflow export, screenshot, or message.

If the Activepieces Cloud UI offers a masked or secret-backed field for this custom header, use it. Otherwise, only continue if you accept that project editors may be able to read the key. For stricter secret handling, use a supported secret manager or a private API proxy rather than putting the key into a shared flow.

## 3. Create the Telegram bot and verify its recipient

### Create the bot

1. In Telegram, search for **@BotFather** and verify that it is the official BotFather account.
2. Send `/newbot` and follow the prompts to choose a display name and a unique username ending in `bot`.
3. Save the bot token in a password manager. Do not paste it into this guide or a screenshot.
4. Open the bot's `t.me` link from the Telegram account that should receive alerts.
5. Press **Start** or send `/start`. A bot cannot start a private conversation before the user starts it.

### Connect the bot in Activepieces

1. In Activepieces, create a temporary flow named `Temporary - Get Telegram Chat ID`.
2. Add the **Telegram Bot** piece and choose its **New Update** trigger.
3. Create a connection using the bot token returned by BotFather. Save the connection in your private Activepieces project.
4. Select **Test** (or the equivalent test-trigger control) to listen for a Telegram update.
5. In Telegram, send `/start` or another message to the bot.
6. Inspect the trigger's test output. Expand the message/chat fields and copy the chat `id`. Do not share the output; it may contain personal information.
7. Stop the test flow. It is only needed to discover the chat ID; the final scheduled flow sends outbound messages and does not need a Telegram trigger.

### Verify sending

1. Create a second temporary flow named `Temporary - Test Telegram Send`.
2. Add **Telegram Bot** -> **Send Text Message** and choose the bot connection you just created.
3. Enter the chat ID from the previous section and a harmless test message such as `PNR tracker test`.
4. Test the step and confirm the message arrives.
5. Turn off or delete the temporary test flows after verification.

The Telegram Bot piece supports a **Send Text Message** action and stores its bot-token connection separately from the flow's ordinary field values. See the [Telegram Bot piece reference](https://www.activepieces.com/pieces/telegram-bot).

## 4. Create the ticket table

1. Open **Tables** in the Activepieces project.
2. Create a table named `pnr_tracker`.
3. Add these fields. Use **Text** for the PNR so any leading zeroes are preserved.

| Field | Type | Purpose |
| --- | --- | --- |
| `tracking_id` | Text | Internal ID, such as `ticket_01` |
| `pnr` | Text | The 10-digit PNR |
| `telegram_chat_id` | Text | Destination chat ID |
| `last_status` | Text | Last successfully saved status and berth |

4. Create one record:
   - `tracking_id`: `ticket_01`
   - `pnr`: your 10-digit PNR
   - `telegram_chat_id`: the chat ID you discovered
   - `last_status`: leave blank for the first run
5. Save the record. Limit access to this project because the table contains PNR and Telegram recipient data.

Activepieces Tables can find records and update a record by its record ID. See [Tables in flows](https://www.activepieces.com/docs/tables/in-flows).

## 5. Prepare the AI agent and its read-only tool

The AI agent needs a model, instructions, a strict step limit, and a tool that supplies trusted status definitions. It must not have access to the Telegram send action or any action that updates `pnr_tracker`.

### Connect an AI model

1. In Activepieces, open **Platform Admin** -> **AI Center** -> **Providers** (the exact menu can depend on your Cloud plan).
2. Add a provider/key that your project can use. The provider docs list **Other (OpenAI Compatible)** for endpoints that follow the OpenAI API.
3. If using Groq, configure the OpenAI-compatible endpoint as `https://api.groq.com/openai/v1`, enter your Groq API key through the provider's credential form, and make an available tool-calling model accessible to this project. The exact Groq model list changes; choose one that currently supports tool calling.
4. If the Cloud UI does not expose provider setup or the Groq-compatible connection, choose a model provider offered by the agent's model selector instead.
5. Test the provider connection. Do not put its key in the prompt, the glossary table, or a normal message field.

The n8n Groq credential does not migrate automatically. Activepieces stores provider credentials separately. A model being available in Activepieces does not mean its inference is free: check provider quotas/billing and Activepieces AI credits before publishing.

### Create a small verified status glossary

The agent must look up meanings instead of guessing them.

1. In **Tables**, create `pnr_status_glossary`.
2. Add these fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `status_key` | Text | Exact API `currentStatus` text, excluding the berth portion |
| `verified_meaning` | Text | Short plain-language definition from a source you trust |
| `caveat` | Text | Important qualification or limits on what the definition means |
| `source_url` | Text | URL of the official/authoritative source |
| `verified_on` | Text | Date you last checked the definition |

3. Add only definitions you have verified from an official railway source or authoritative documentation. Set `status_key` to the exact `currentStatus` text observed in the API, excluding berth. Do not normalize or shorten it unless you have verified a stable code format and document that rule for the agent.
4. Do not copy passenger names, PNRs, chat IDs, or booking-specific data into this glossary.
5. If you do not have a verified definition for a status key, leave it out. The agent should then produce a cautious generic explanation.

### Build a callable glossary lookup flow

This flow gives the agent a narrow, read-only tool. The agent can request a glossary entry but cannot change the table.

1. Create a flow named `Tool - Look Up PNR Status Meaning`.
2. Add **Sub Flows** -> **Callable Flow** as its trigger.
3. Configure the trigger's sample data/input with one text field named `status_key`. Use a placeholder sample such as `EXAMPLE`; do not use a real PNR or passenger data.
4. Add **Tables** -> **Find Records**:
   - Table: `pnr_status_glossary`
   - Filter: `status_key` **Equals** the callable trigger's `status_key` input
   - Limit: `1`
5. Add **Sub Flows** -> **Return Response** after the lookup. Return the matching row (or an empty result when no row is found). Test the callable flow and confirm the response includes the definition, caveat, source URL, and verification date for a known key, and no definition for an unknown key.
6. Publish the callable flow. Agent tools can only call a flow that is available in the same Activepieces project and has the required callable trigger.

### Create and configure the agent

1. Open **Agents** and create an agent named `PNR Daily Status Explainer` in the same project as the scheduled flow and glossary lookup flow.
2. Add the following instructions (adjust the tool's displayed name if needed):

   ```text
   You explain the result of a daily PNR status fetch.

   You receive previous_status and current_status as raw strings. They may include a status and berth separated by //. You also receive comparison, computed deterministically by the flow as one of: initial, unchanged, changed. Trust that label. Do not independently decide whether a change happened or whether a notification should be sent.

   Use the read-only "Tool - Look Up PNR Status Meaning" flow for any status key whose meaning you need. For each status string, use the exact text before the first // as status_key; do not shorten, normalize, or infer a different code. Look up the current status and, when comparison is changed, the previous status too. Use only definitions returned by that tool. If a definition is missing, unclear, or conflicts with the supplied status, do not guess.

   Return a concise, neutral explanation of the fetch. For initial, describe it as the first recorded check. For unchanged, say that the current result matches the previous result. For changed, describe the difference using only the supplied values and verified glossary entries. Do not claim that a journey is guaranteed, that a passenger should board, or that a status has a meaning not present in the lookup result. Do not give travel advice.

   Never request or expose the full PNR, passenger names, or Telegram chat ID. You have no permission to send messages or update records. If no verified meaning is available, use a generic explanation and advise checking the official railway enquiry.
   ```

3. Under **Agent Tools**, add the flow `Tool - Look Up PNR Status Meaning`. Do not add Telegram, HTTP, or table write/update actions as agent tools.
4. Select the model connection configured above. Keep the agent in the same project so it can access the callable flow.
5. Set **Max Steps** to `4` so it can perform a small number of glossary lookups without an unbounded tool loop.
6. Enable structured output with these fields:
   - `daily_summary` - Text: one short, user-facing explanation of the fetch, grounded in the supplied comparison and glossary result, or a generic fallback when the lookup is missing.
   - `glossary_entry_found` - Boolean: true only when the tool returned a relevant verified entry; otherwise false.
7. Test the agent with fake initial, unchanged, and changed status pairs that contain no real PNR. Confirm it respects the supplied `comparison` value, calls only the lookup flow, and returns both structured fields.
8. Test an unknown status key. Confirm it does not invent a definition, returns a generic `daily_summary`, and sets `glossary_entry_found` to false.
9. Publish the agent. The scheduled flow's Run Agent step uses the published version.

Activepieces agents can call individual piece actions or callable flows. Their structured output can be consumed by a flow, and **Max Steps** limits how many actions an agent takes in a run. See [Create an agent](https://www.activepieces.com/docs/agents/create), [Agent Tools](https://www.activepieces.com/docs/agents/tools), and [Agents in Flows](https://www.activepieces.com/docs/agents/in-flows).

## 6. Build the scheduled flow

### Create the flow and schedule

1. Create a flow named `PNR Status Tracker`.
2. Add the **Schedule** piece as the trigger.
3. Choose **Cron Expression**.
4. For one check every day at 9:15 AM, enter:

   ```text
   15 9 * * *
   ```

5. Set the timezone to `Asia/Kolkata` (IST).
6. Save the trigger. This schedules one fetch at 09:15 IST each day. Confirm the next run shown in the UI before publishing.

The Schedule piece has a **Cron Expression** trigger with a timezone field. `15 9 * * *` means minute 15 of hour 9 each day in the selected timezone. See the [Schedule piece reference](https://www.activepieces.com/pieces/schedule).

### Find the ticket record

1. Add **Tables** -> **Find Records** after the schedule.
2. Select `pnr_tracker`.
3. Add a filter:
   - Field: `tracking_id`
   - Operator: **Equals**
   - Value: `ticket_01`
4. Set the limit to `1`.
5. Test the step. Confirm exactly one record is returned and inspect its output. Identify:
   - the record ID (needed by the Update Record action)
   - `pnr`
   - `telegram_chat_id`
   - `last_status`
6. If the action returns a list, use the data selector/formula editor to select the first returned record. Activepieces formulas include `first_item(list)` if you need to select the first item explicitly.

If the test returns no records, stop and fix the table or filter before building the request. Do not allow the flow to continue with an empty PNR.

### Call the PNR API

1. Add **HTTP** -> **Send HTTP request** after **Find Records**.
2. Configure:
   - Method: `GET`
   - URL: `https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/` followed by the `pnr` value from the first matching table record. Insert the PNR using Activepieces' data selector; do not type the actual PNR into the guide or a screenshot.
   - Authentication: **None**
   - Headers:
     - `X-RapidAPI-Key`: your RapidAPI key
     - `X-RapidAPI-Host`: `irctc-indian-railway-pnr-status.p.rapidapi.com`
   - Body: none
3. Test the HTTP action. A successful result should include the JSON fields confirmed in section 2.
4. Expand the HTTP result in the test output. Depending on the piece version, the JSON may appear under a `body` object or directly in the output. Use the data selector to identify the actual paths for:
   - `success`
   - `data.passengerList[0].currentStatus`
   - `data.passengerList[0].currentBerthNo`
5. If your API response is not parsed as JSON, check the response and content-type shown by the test output. Do not guess the paths; use the response returned by your RapidAPI test.

The HTTP piece supports arbitrary request headers and returns the response for later steps. See the [HTTP piece reference](https://www.activepieces.com/pieces/http).

### Define the status value

The n8n version stores status and berth in one string, separated by `//` with no spaces. Recreate the same comparison value in Activepieces with its formula editor. Keeping the delimiter identical also lets you copy an existing `last_status` value without causing a false change:

```text
combine(currentStatus; currentBerthNo; "//")
```

Here, `currentStatus` and `currentBerthNo` mean the dynamic values selected from the HTTP step's actual test output. In the formula editor, use the data selector to insert both values; do not leave the words `currentStatus` or `currentBerthNo` as literal text. Activepieces formula arguments are separated by semicolons. See [Data Manipulation Functions](https://www.activepieces.com/docs/flows/formula-reference).

Use this same formula as the Code step's `current_status` input and for the final `last_status` table update.

## 7. Validate, compare, explain, and notify

### Gate invalid API results

1. Add a **Router** after the HTTP action.
2. Create a branch named `Valid PNR result`.
3. Set the branch to require **all** conditions:
   - API `success` equals Boolean `true`.
   - The API's raw `currentStatus` field is not empty.
   - The combined current status formula from section 6 is not empty.
4. Put the rest of the steps below inside this branch. Leave the no-match path empty. An API error, unsuccessful response, or missing status must not send a status notification or overwrite `last_status`.

### Compute the comparison deterministically

1. Inside `Valid PNR result`, add a **Code** step.
2. Add two Code inputs using the data selector:
   - `previous_status`: `last_status` from the matching `pnr_tracker` record
   - `current_status`: the combined current status formula from section 6
3. Use this code:

   ```javascript
   export const code = async (inputs) => {
     const previous = String(inputs.previous_status ?? "");
     const current = String(inputs.current_status ?? "");

     if (!current.trim()) {
       throw new Error("Current status is empty; do not notify or save it.");
     }

     if (!previous.trim()) {
       return {
         previous_status: previous,
         current_status: current,
         comparison: "initial",
         notification_line: `First successful check. Current status: ${current}.`,
       };
     }

     if (previous === current) {
       return {
         previous_status: previous,
         current_status: current,
         comparison: "unchanged",
         notification_line: `No change since the previous check. Current status: ${current}.`,
       };
     }

     return {
       previous_status: previous,
       current_status: current,
       comparison: "changed",
       notification_line: `Status changed from ${previous} to ${current}.`,
     };
   };
   ```

4. Test the Code step with sample values for all three cases: blank previous status, matching previous/current status, and different previous/current status. Confirm it returns `initial`, `unchanged`, and `changed` respectively.

The Code step classifies the comparison; the LLM must not make this decision. For an Activepieces Code step, map the two inputs through the input fields above the editor. See [Passing Data](https://www.activepieces.com/docs/flows/passing-data).

### Run the agent for every valid fetch

1. Add **AI** -> **Run Agent** after the Code step.
2. Select `PNR Daily Status Explainer`. Leave **AI Model** empty if the selected agent already owns its model configuration.
3. In the prompt, insert the Code step's `previous_status`, `current_status`, `comparison`, and `notification_line` with the data selector.
4. Use prompt text such as:

   ```text
   Explain this daily PNR status fetch using your read-only glossary tool.
   comparison: [insert comparison from the Code step]
   previous_status: [insert previous_status from the Code step]
   current_status: [insert current_status from the Code step]
   notification_line: [insert notification_line from the Code step]
   Return the configured structured fields. Do not change the comparison label or invent facts.
   ```

5. Do not pass the PNR, `tracking_id`, Telegram chat ID, or the full HTTP response.
6. Confirm the result contains `daily_summary` and `glossary_entry_found`. The latter is agent-reported information for inspection; do not use it to decide whether to send or save.
7. In the Run Agent step's error handling options, enable **Continue on Failure** (or the equivalent option in your UI). The flow should still send its deterministic status notification if the model or glossary tool is temporarily unavailable.

### Send exactly one scheduled status message

1. Add **Telegram Bot** -> **Send Text Message** after **Run Agent**.
2. Configure:
   - Connection: the bot connection created in section 3
   - Chat ID: `telegram_chat_id` from the matching table record
   - Message: insert `notification_line` from the Code step, then `daily_summary` from the agent, then append a fixed reminder such as `Check the official railway enquiry for details.`
3. Keep the message free of passenger names and the full PNR.

If the Agent's output may be missing after a failed step, use `if_empty(agent.daily_summary; "AI explanation unavailable.")` in the message. The `notification_line` and official-enquiry reminder are deterministic, so the Telegram message can still be sent when the LLM fails.

### Save only after Telegram succeeds

1. Add **Tables** -> **Update Record** after the Telegram action.
2. Configure:
   - Table: `pnr_tracker`
   - Record ID: the ID from **Find Records**
   - `last_status`: the combined current status formula from section 6
3. Keep this update after the Telegram action. If the Telegram step fails, the old status remains saved and the next daily run can retry. If the agent fails but Continue on Failure is enabled, send the deterministic notification with the fallback explanation, then save the status.

The schedule is the once-a-day control: `15 9 * * *` in `Asia/Kolkata` triggers the flow once daily at 9:15 AM IST. Manual test runs also send messages, so finish testing before publishing and do not manually run the live flow if you need exactly one scheduled notification per day. A failed API fetch cannot produce a verified status notification; inspect the run history and correct the issue.

## 8. Test the flow before publishing

Use the flow builder's **Test** or **Run** control to run a test execution. Inspect the test output and run history after each test.

### Test 1: first successful check

1. Confirm the table record's `last_status` is blank.
2. Run the flow once.
3. Confirm:
   - the table lookup returns exactly one record;
   - the HTTP action returns a successful response and a non-empty current status;
   - the Code step returns `comparison: initial`;
   - the agent returns a short initial-check explanation;
   - one Telegram message is sent;
   - `last_status` is updated to the combined status and berth after Telegram succeeds.

### Test 2: unchanged status

1. Run the flow again while the provider still returns the same status and berth.
2. Confirm the Code step returns `comparison: unchanged`, the agent runs, one Telegram message says there was no change, and the table remains at the same status.

### Test 3: changed status

This test sends a real Telegram message to the configured chat.

1. Confirm the direct Telegram test from section 3 worked.
2. Temporarily change the table's `last_status` to a clearly fake value such as `TEST_OLD`.
3. Run the flow once.
4. Confirm the Code step returns `comparison: changed`, the agent calls the read-only glossary flow if needed, and the Telegram message includes the old/new statuses plus the agent's short explanation.
5. Confirm the flow then updates `last_status` to the real current result.
6. Confirm the table now has the real current value. If the Telegram action failed, do not manually mark the notification as sent; fix the connection and run again.

### Test 4: unknown glossary entry

1. Use the agent's own **Test** view with fake status values that are not present in the glossary.
2. Confirm it returns a cautious generic `daily_summary` and `glossary_entry_found` is false.
3. Do not add an unverified definition just to make this test pass.

### Test 5: invalid API result

Use a safe test response or temporary test data where `success` is false or `currentStatus` is empty. Confirm the valid-result branch does not run, no agent call or Telegram message occurs, and `last_status` is not overwritten.

If Telegram succeeds but the following table update fails, a later run can send a duplicate notification. This simple workflow is not transactionally atomic across Telegram and the table. For this single-booking tracker, monitor run history and manually correct the table if that rare case occurs.

## 9. Publish and monitor

1. Review the flow's test runs and confirm all five test outcomes above.
2. Select **Publish**. Activepieces publishing turns on the flow by default; verify the flow status is enabled.
3. Confirm the schedule timezone and next expected run time.
4. Check the run history after the first scheduled execution.
5. Check RapidAPI request usage after the first few days. The daily schedule makes about 30 requests per 30-day month for one booking; keep the 9:15 IST cadence unless you intentionally want to change the notification time/frequency.
6. Review Activepieces credit usage and your model-provider usage before each monthly reset. The schedule runs about 30 times per 30-day month; the agent and its glossary tool run on every valid fetch. AI/model and tool usage can add credits or provider charges, so use the project usage page rather than assuming the flow stays within the allowance.
7. Keep the PNR table and execution data private. Limit project access, avoid sharing screenshots that expose PNR/API data, and periodically review retention and deletion settings available on your plan.

Activepieces changes do not take effect in a live flow until published. See [Publishing Flows](https://www.activepieces.com/docs/flows/publishing-flows).

## 10. Troubleshooting

### No table record is found

- Confirm the table is named `pnr_tracker`.
- Confirm the record's `tracking_id` is exactly `ticket_01`.
- Confirm the Find Records filter is an exact text match and its limit is one.
- Do not publish until the test returns the expected single record.

### RapidAPI returns an authentication or quota error

- Recheck `X-RapidAPI-Key`.
- Recheck `X-RapidAPI-Host` is `irctc-indian-railway-pnr-status.p.rapidapi.com`.
- Confirm the RapidAPI subscription is active and the request quota has not been reached.
- Inspect the HTTP test output, but do not copy a secret-bearing request into a screenshot or chat.

### Current status is empty or does not match the API result

- Expand the HTTP step's test output.
- Confirm the response still contains `data.passengerList[0].currentStatus` and `data.passengerList[0].currentBerthNo`.
- Re-select the fields with the data selector if the provider changed its response schema.
- Confirm the status formula uses dynamic values and not literal field-name text.

### Telegram action fails

- Confirm the bot token connection is selected on the Telegram action.
- Confirm you opened the bot and sent `/start` from the destination account.
- Confirm the chat ID in the table is the chat ID from the bot's New Update output.
- Confirm the Telegram action is before the final table update.

### The flow runs but sends no message

- A message is expected for every valid fetch, including the first fetch and an unchanged status.
- Confirm the valid-result Router branch matched.
- Check the Code step's `comparison` output and the Run Agent step output.
- If the API response was invalid, no status notification is sent because there is no verified status to report.
- If the agent failed, confirm **Continue on Failure** is enabled and that the Telegram message uses the `if_empty` fallback for `daily_summary`.

### The agent invents or overstates a status meaning

- Confirm the agent has only the read-only glossary lookup flow as a tool.
- Check that the glossary entry is sourced and current; remove any unverified definition.
- Tighten the agent instructions so unknown or conflicting results use the generic explanation.
- Keep the fixed official-enquiry reminder in the Telegram message. Never let the LLM write travel guarantees or advice.

### The agent or model provider fails

- Inspect the flow run and the agent's Runs view for the failure and tool inputs/outputs.
- Confirm the AI provider connection is available to the same project and the selected model supports tool calling.
- Check model-provider rate limits/billing and Activepieces AI credits.
- Confirm **Continue on Failure** is enabled and the message uses a neutral fallback. The flow should still send the deterministic status line and save the valid fetched status after Telegram succeeds.

### Runs stop after monthly credits are used

- Check the project's current plan and usage page.
- If you need to keep the 9:15 AM daily notification, check the model/tool usage or select a lower-cost supported model before changing the schedule.
- Do not assume the free allowance or credit behavior will remain unchanged; confirm the latest [Activepieces pricing](https://www.activepieces.com/pricing).

## 11. Useful next agentic extensions

Add these one at a time, keeping fixed rules and side effects in the flow:

1. **Status history:** append each successful check to a `pnr_status_history` table. Give the agent read-only access to recent history so it can summarize how the booking changed over time and add that context to the daily notification.
2. **Natural-language status Q&A:** add a separate Telegram inbound flow that accepts a question, passes only the relevant booking/status data to a read-only agent, and returns an answer. Keep it read-only; never expose the PNR in the chat response.
3. **Human review for uncertain results:** if the glossary lookup is missing or inconsistent, route the agent's summary to a review step or a separate admin notification instead of presenting an interpretation as fact.
4. **Notification preferences:** add user-selected language and quiet hours in the table. Let the agent translate or adapt tone, but have the flow enforce quiet hours and notification policy.
5. **Multiple bookings:** process records in a loop, pass only one booking's status strings to each agent call, and enforce API rate limits before scaling the schedule.

Do not add access to payment, booking modification, cancellation, or passenger identity data just to make the agent more autonomous. For this use case, read-only lookup plus a structured explanation is a useful agentic boundary.

## References

- [Activepieces Cloud pricing](https://www.activepieces.com/pricing)
- [Activepieces Schedule piece](https://www.activepieces.com/pieces/schedule)
- [Activepieces Tables in flows](https://www.activepieces.com/docs/tables/in-flows)
- [Activepieces formula reference](https://www.activepieces.com/docs/flows/formula-reference)
- [Activepieces Agents](https://www.activepieces.com/docs/agents/overview)
- [Activepieces agent tools](https://www.activepieces.com/docs/agents/tools)
- [Activepieces agents in flows](https://www.activepieces.com/docs/agents/in-flows)
- [Activepieces AI provider setup](https://www.activepieces.com/docs/admin-guide/guides/setup-ai-providers)
- [Activepieces Sub Flows piece](https://www.activepieces.com/pieces/subflows)
- [Activepieces HTTP piece](https://www.activepieces.com/pieces/http)
- [Activepieces Telegram Bot piece](https://www.activepieces.com/pieces/telegram-bot)
- [Activepieces flow publishing](https://www.activepieces.com/docs/flows/publishing-flows)
- [RapidAPI IRCTC Indian Railway PNR Status](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations)
- [Telegram Bot API](https://core.telegram.org/bots/api)
- [Groq OpenAI compatibility](https://console.groq.com/docs/openai)
