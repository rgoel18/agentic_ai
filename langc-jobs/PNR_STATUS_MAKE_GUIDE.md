# Daily Train PNR Status Tracker (Make, RapidAPI, Telegram, and AI Agent)

This guide rebuilds the single-booking PNR tracker from `PNR_STATUS_AGENT_GUIDE.md` as a scheduled Make scenario. It fetches the PNR once a day at 9:15 AM IST, compares the result with the previous status, asks a bounded AI agent to explain the result, sends one Telegram message for every valid fetch, and then saves the latest status.

The flow owns status comparison, notification timing, message delivery, and state updates. The AI agent adds a short explanation and can look up verified status definitions using a read-only Google Sheets tool. The agent cannot call the PNR API, send Telegram messages, or change the saved status.

## What this guide assumes

- You have a Make account and have reviewed its current Free plan limits.
- Your RapidAPI subscription for **IRCTC Indian Railway PNR Status** is active.
- You are tracking one booking with the internal ID `ticket_01`.
- You want a private, one-to-one Telegram notification.
- You want one scheduled PNR fetch and notification per day at 9:15 AM India Standard Time (IST).
- You want to learn agentic workflow patterns without paying for a custom AI provider connection. This guide uses Make's built-in AI Provider, which Make currently lists as available on all plans.

This guide intentionally sends a message on the first successful fetch and on later fetches even when the status is unchanged. Invalid API results do not produce a status notification because there is no verified status to report.

## 1. Understand the Free plan and scenario behavior

Make currently lists 1,000 credits per month on its Free plan. Most module operations use credits; Make AI Agent (New) also uses credits for the operation and AI token usage. The exact total depends on how many modules and glossary lookups run. Iterating the passenger list can add operations per passenger. A once-daily schedule gives about 30 fetches in a 30-day month, but do not assume that the AI usage will fit without checking the usage panel.

Make's built-in AI Provider is available on all plans. Connecting a custom provider such as Groq is currently a paid-plan feature. The Make AI Agent (New) app is in open beta, so features and pricing can change. This guide uses the built-in provider rather than a Groq key.

Make Free currently allows 1 MB of Data Store storage, enough for one small tracker store. The Data Store is used for the one booking's current state. Google Sheets is used separately for a small, read-only glossary that the agent can search.

Check current terms before publishing:

- [Make pricing](https://www.make.com/pricing)
- [Make AI Agent (New) app and credit use](https://help.make.com/make-ai-agent-new-app)
- [Make Data Stores](https://help.make.com/l6du-data-stores)

RapidAPI has its own request quota and billing terms. Telegram has its own API limits.

## 2. Workflow overview

```text
Scenario schedule (daily at 09:15, organization timezone Asia/Kolkata)
  -> Data Store: Get ticket_01 (PNR for the request)
  -> HTTP: Request PNR status from RapidAPI
  -> Filter: Continue only for a valid API response and non-empty passenger list
  -> Iterator: emit one bundle per passenger
  -> Text Aggregator: build one numbered line per passenger
  -> Tools: Set current_status from the full aggregate
  -> Data Store: Get ticket_01 again (previous status and Telegram chat ID)
  -> Tools: Set comparison (initial / unchanged / changed)
  -> Make AI Agent (New): explain result; use read-only glossary lookup tool
  -> Telegram Bot: send one notification
  -> Data Store: update last_status
```

The stored status contains every item in `data.passengerList`, in API order. Each passenger gets a numbered line with `currentStatus` and `currentBerthNo`. A change to any passenger's status or berth makes the full saved value different and is reported.

The three deterministic comparison labels mean:

- `initial`: no previous status has been saved.
- `unchanged`: the full current passenger list exactly matches the saved value.
- `changed`: at least one passenger's status, berth, or position in the API list differs from the saved value.

The AI agent receives the full previous/current passenger lists and the comparison label. It is not asked to decide whether the status changed.

## 3. Set the organization timezone

Make uses the organization's timezone for scheduled scenario execution. Set it before configuring the scenario schedule.

1. In Make, open your profile menu and choose **Profile**.
2. Open **Time zone options**.
3. Under your organization, select `Asia/Kolkata`.
4. Save the change.
5. Return to the Scenario Builder and verify the scheduled run time after you configure it in section 8.

If your organization's timezone is already set to `Asia/Kolkata`, leave it unchanged. See [Manage time zones](https://help.make.com/manage-time-zones).

## 4. Confirm the RapidAPI request

1. Open the [RapidAPI listing](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations) and sign in.
2. Confirm your plan, request quota, and billing terms.
3. Select **PNR Status** from the endpoint list. The shared page may initially show **Trains Between Stations**, which is a different operation.
4. Confirm the method is `GET` and the endpoint is:

   ```text
   https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/{pnrNumber}
   ```

5. Test the endpoint using your own PNR in RapidAPI. Confirm the response includes:
   - `success`
   - `data.passengerList`
   - `data.passengerList[]` with one item per passenger
   - each item's `currentStatus`
   - each item's `currentBerthNo`
6. Confirm the host is `irctc-indian-railway-pnr-status.p.rapidapi.com`. If RapidAPI shows a different host or response shape, use what your test actually returns.

Do not paste your PNR or API key into this guide, screenshots, or chat. PNR responses contain personal journey data. RapidAPI is a third-party source; verify important travel information with an official railway enquiry.

## 5. Create and test the Telegram bot

### Create the bot

1. In Telegram, search for the official **@BotFather** account.
2. Send `/newbot` and follow the prompts to choose a display name and unique username ending in `bot`.
3. Save the returned bot token in a password manager. Do not share it.
4. Open the bot's `t.me` link from the Telegram account that should receive notifications.
5. Press **Start** or send `/start`. A bot cannot start a private chat before the user starts it.

### Connect Telegram to Make and find the chat ID

1. Create a temporary Make scenario named `Temporary - Get Telegram Chat ID`.
2. Add **Telegram Bot** -> **Watch Updates**.
3. Create a Telegram Bot connection and enter the BotFather token in the connection form. Save the connection.
4. Run the trigger once so it listens for an update.
5. Send `/start` or another message to your bot in Telegram.
6. Open the Watch Updates output. Find `Message` -> `Chat` -> `ID`; save that chat ID privately.
7. Stop the test scenario. The final tracker scenario sends outbound messages and does not need Watch Updates.

### Verify outbound sending

1. Create a second temporary scenario named `Temporary - Test Telegram Send`.
2. Add **Telegram Bot** -> **Send a Text Message or a Reply**.
3. Select the connection you created above, enter the chat ID, and use a harmless test such as `PNR tracker test`.
4. Run the module once and confirm that the message arrives.
5. Turn off or delete the temporary scenarios after testing.

Do not share the BotFather token or the Watch Updates output. See Make's [Telegram Bot app reference](https://apps.make.com/telegram).

## 6. Create the tracker Data Store

Make Data Stores persist values between scenario runs. The Free plan currently lists 1 MB of storage, enough for this one-row tracker.

### Create the data structure and store

1. In Make's left navigation, open **Data stores** and select **Add data store**.
2. Name the store `pnr_tracker`.
3. Create a data structure with these fields:

| Field | Type | Purpose |
| --- | --- | --- |
| `pnr` | Text | The 10-digit PNR; use text to preserve leading zeroes |
| `telegram_chat_id` | Text | The notification destination |
| `last_status` | Text | Previous successful numbered list of all passenger statuses and berths; leave blank initially |

4. Allocate the minimum available storage needed for one record and save the Data Store.

### Seed the record

Create one record using **Data store** -> **Add/Replace a Record**. You can run this module once in a temporary scenario, or use the Data Store record editor if your UI offers one.

- Data store: `pnr_tracker`
- Key: `ticket_01`
- Overwrite existing record: enabled only if you intentionally need to replace an existing seed
- `pnr`: your PNR as text
- `telegram_chat_id`: the private chat ID from section 5
- `last_status`: leave blank for the first run

Confirm that `ticket_01` exists before proceeding. Do not put a real PNR in the key. Limit access to the Make organization because this record contains journey and recipient data.

The relevant Data Store actions are **Get a Record**, **Add/Replace a Record**, and **Update a Record**. See [Make Data Stores](https://help.make.com/l6du-data-stores).

## 7. Create a verified status glossary for the agent

The agent will have one read-only lookup tool. It can search this glossary but cannot edit it.

1. In Google Sheets, create a private spreadsheet named `PNR Status Glossary`.
2. Create a worksheet named `status_glossary`.
3. Put the actual field names in row 1, one per column:
   - A1: `status_key`
   - B1: `verified_meaning`
   - C1: `caveat`
   - D1: `source_url`
   - E1: `verified_on`

   These are the sheet headers. Do not put `Column` and `Purpose` in row 1; those words only describe the fields in this guide.
4. Starting in row 2, add one real glossary entry per row. For example, column A contains an exact API value such as `CNF` or `RAC`; columns B-E contain its verified meaning, caveat (or blank), authoritative source URL, and verification date. Do not copy the field names themselves into column A as data rows.
5. Add only definitions you have verified from an official railway source or authoritative documentation. Do not guess definitions or enter booking-specific data.
6. If you do not have a verified definition for a status, leave it out. The agent should use a cautious generic note instead.
7. Keep the sheet private and do not share it publicly.

The tool uses an exact `status_key` match. If the provider's status text includes a changing suffix or count, do not ask the model to normalize it by guessing. Only add a stable key if the API documentation supports that normalization and you have documented it in the agent instructions.

## 8. Build the daily scenario

### Create the scenario and schedule

1. Select **Create a new scenario** and name it `PNR Status Daily Check`.
2. Add the first module **Data store** -> **Get a Record**.
3. Select `pnr_tracker` and enter key `ticket_01`.
4. Run the module once and confirm it returns the PNR, Telegram chat ID, and `last_status`.
5. Open **Schedule settings** in the scenario toolbar.
6. Choose **Daily** and set the time to `09:15`.
7. Confirm the organization timezone is `Asia/Kolkata` and the next run shown by Make is 09:15 IST.

Make can schedule scenarios using the toolbar's schedule settings; the schedule applies even when the scenario begins with a non-trigger module such as Data Store -> Get a Record. See [Schedule a scenario](https://help.make.com/schedule-a-scenario).

### Add the RapidAPI HTTP request

1. Add **HTTP** -> **Make a request** after **Get a Record**. Prefer the current HTTP app version shown in your Make account (the newer app is HTTP V4).
2. Configure the request:
   - Authentication type: **API key**
   - Credentials/keychain: create a key with the header name `X-RapidAPI-Key`, place it in the request header, and enter the RapidAPI key in the credential form
   - URL: type `https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/`, then insert the `pnr` data token from **Get a Record** immediately after the final slash. The completed request must be `/getPNRStatus/<mapped PNR>`; do not leave the URL ending at `/getPNRStatus/` and do not type `{pnrNumber}` literally.
   - Method: `GET`
   - Header: `X-RapidAPI-Host` = `irctc-indian-railway-pnr-status.p.rapidapi.com`
   - Body: none
   - Parse response: enabled, if the HTTP module shows this option
3. Run the HTTP module once. Inspect the parsed response and identify the `success` field and the full `data.passengerList[]` array. Confirm that each passenger item exposes `currentStatus` and `currentBerthNo`.
4. Make's Iterator will process every array item as a separate bundle. If the mapper does not show the passenger fields yet, run the HTTP module once successfully so Make can learn the response structure.
5. Confirm the PNR is mapped from the Data Store and was not typed directly into the URL or scenario notes.

Use the HTTP module's API-key keychain rather than typing the RapidAPI key into an ordinary header field. Make documents keychain storage for HTTP credentials. See [HTTP modules](https://apps.make.com/http).

### Add a filter for valid API results

In Make, a filter is **not a module** and will not appear in the app/module search. It is a condition attached to the connecting line between two modules.

1. Add **Flow Control** -> **Iterator** after the HTTP module first, then connect it to the HTTP module. The filter will go on this connection, before the Iterator runs.
2. Click the connecting line or the small dots/wrench between **HTTP** and **Iterator**. Choose **Set up a filter**. Depending on the editor view, you can also right-click the connection and choose **Set up a filter**.
3. In the filter panel, set the label to `Valid PNR response`.
4. Under **Condition**, map the HTTP response's `success` value from the data panel. Select the Boolean operator **Equal to** and set the value to `true`.
5. Add a second condition using **AND**. Map `data.passengerList` (or the equivalent array token shown by your HTTP module) and select **Exists**.
6. Select **Save** in the filter panel, then save the whole scenario with the toolbar's **Save** control.

The filter should appear as a labeled funnel/condition on the connection; it will not add a separate module bubble to the canvas. If `success` or `passengerList` is missing from the mapping panel, run the HTTP request successfully once, then reopen the filter and select the learned output fields. If your HTTP output does not expose the array as a filterable field, keep the `success = true` condition and rely on the Text Aggregator's **Stop processing after an empty aggregation** option for an empty passenger list.

If the filter does not pass, the scenario stops before sending a status notification or overwriting `last_status`. An empty array produces no Iterator bundles; with the empty-aggregation option enabled, it also stops without sending a notification. See Make's [Filtering guide](https://help.make.com/filtering).

### Iterate and aggregate every passenger

The Iterator was added before configuring the filter so there would be a connection to attach the filter to. Now configure that Iterator:

1. In **Array**, map the complete `data.passengerList[]` array from the HTTP module. Do not select a single item.
2. Run the scenario once through the Iterator and confirm one bundle is produced for each passenger. Each bundle should expose that passenger's `currentStatus` and `currentBerthNo`. The Iterator also exposes **Bundle order position**, which is used to number the passenger lines.
3. Add **Tools** -> **Text Aggregator** after the Iterator.
4. Set **Source module** to the Iterator and **Row separator** to **New row**. Leave **Group by** empty.
5. In the Text field, compose one row using mapped values from the Iterator:

   ```text
   Passenger [Bundle order position]: Status [currentStatus] // Berth [currentBerthNo]
   ```

   Type the fixed labels and separators, then insert the three green mapping tokens from the Iterator. The brackets above are placeholders, not text to type. Do not type `ifempty(...)` as plain text in this field; this row should contain the API values directly. Do not filter individual passengers out; the message must preserve an entry for every item in `passengerList`.
6. Enable **Stop processing after an empty aggregation** if the Text Aggregator exposes that option. This prevents a missing/empty array from continuing as if it contained passenger statuses.
7. Add **Tools** -> **Set variable** after the Text Aggregator. Name the variable `current_status` and map the Text Aggregator's `text` output field. Do not map the entire `[bundle]`; the value must be the aggregated passenger lines as plain text. If `text` is not visible in the mapper yet, run the scenario through the Text Aggregator once, then reopen the mapping panel.
8. Add **Data store** -> **Get a Record** again after `current_status`, using store `pnr_tracker` and key `ticket_01`. This second read makes the saved `last_status` and `telegram_chat_id` available after the aggregation step.

The resulting value should contain one numbered line for each passenger, for example:

   ```text
   Passenger 1: Status <status>// Berth <berth>
   Passenger 2: Status <status>// Berth <berth>
   ```

If the API provides a stable passenger number field, you may use it instead of **Bundle order position**. Otherwise, the numbering follows the API array order. If the provider reorders the array between fetches, the full-string comparison can label the result `changed` even if the individual statuses did not change.

### Build the comparison variable

1. Add another **Tools** -> **Set variable** module after the second **Get a Record**. Name the variable `comparison`.
2. Build the value with Make's `if`, `length`, `ifempty`, and `equal` functions. Use the mapper to insert `last_status` from the second **Get a Record** and `current_status` from the Set variable:

   ```text
   if(
     length(ifempty(<last_status token>; "")) = 0;
     "initial";
     if(
       equal(ifempty(<last_status token>; ""); <current_status token>);
       "unchanged";
       "changed"
     )
   )
   ```

   Clear the value field and rebuild the expression using the mapping panel's **General functions** tab: select/insert `if`, `length`, `ifempty`, and `equal` from that tab, then place the mapped values from the module data panel into the function arguments. Do not paste or type the function names and parentheses as ordinary text. Make may display the finished formula as a single line; the run output must evaluate to just one label.
3. Test the formula with three sample cases:
   - blank `last_status` -> `initial`
   - identical full passenger list -> `unchanged`
   - any passenger's status or berth differs -> `changed`
4. Run this Set variable module and inspect its output. It must be exactly `initial`, `unchanged`, or `changed`; if the output contains the `if(...)` expression itself, the value is being passed as text rather than evaluated by Make.

The exact comparison remains deterministic and does not depend on the AI output. See [General functions](https://help.make.com/general-functions) and [Text and binary functions](https://help.make.com/text-and-binary-functions).

## 9. Add the Make AI Agent (New)

### Add the agent module and choose the Free-plan provider

1. Add **Make AI Agent (New)** -> **Run an agent** after the `comparison` variable.
2. For **Connection**, select **Make's AI Provider**. This is available on all plans; do not select a custom provider connection on the Free plan.
3. Choose an available model that supports tool use. Use a low-cost option for this short daily task; model availability and credit usage can change.
4. Leave **Conversation ID** blank so each daily run is stateless and does not carry previous booking data into later runs.
5. Add these inputs to the agent prompt using mapped values:
   - `previous_status`: the complete `last_status` passenger list from the second Data Store read after aggregation
   - `current_status`: the complete `current_status` variable from the Text Aggregator
   - `comparison`: the `comparison` variable
6. Do not pass the PNR, Telegram chat ID, or the complete HTTP response.

Make AI Agent (New) is in open beta. Its built-in Make AI Provider can be used on all plans, while custom AI provider connections are paid-plan features. See [Make AI Agent (New)](https://help.make.com/make-ai-agent-new-app).

### Add a read-only glossary tool

1. In the Run an agent module, select **Add tool** -> **Module**.
2. Search for **Google Sheets** and select its **Search Rows** module.
3. Create/select the Google Sheets connection for the private glossary from section 7.
4. Pin the spreadsheet and `status_glossary` worksheet in the tool configuration.
5. In the Search Rows filter, select the `status_key` column (Column A if that is where the header is), choose **Text operators** -> **Equal to**, and enable **Let AI Agent decide** under the comparison-value field. This lets the agent pass a status code such as `CNF` or `RAC` at tool-call time; do not leave the literal text `status_key` as the comparison value. Click **Add details** and describe the input as: `The exact currentStatus code to look up (for example, CNF or RAC). Do not include the passenger number, the word Status, or the berth.` Keep the Spreadsheet Name, Sheet Name, and Table contains headers fixed rather than agent-controlled, and return at most one row.
6. Give the tool a clear name/description, for example:

   ```text
   Name: Look up verified PNR status meaning
   Description: Read one exact status_key from the private status_glossary worksheet.
   Return only verified_meaning, caveat, source_url, and verified_on.
   This tool is read-only. Do not use it to look up passenger or booking records.
   ```

7. Do not add Telegram sending, HTTP requests, or Data Store update actions as agent tools. The scenario, not the agent, owns these side effects.
8. In **Tool outputs** (if available), return only the four glossary fields above to limit context and token use.

Make AI Agent (New) supports module, scenario, MCP, and agent tools. Keep this agent's tool list to the single read-only glossary lookup. See [Make AI Agent tools and best practices](https://help.make.com/make-ai-agent-new-best-practices).

### Configure instructions, limits, and output

Use these instructions (adjust the tool name if Make displays it differently):

```text
You explain the result of one daily PNR status fetch for all passengers.

Inputs:
- previous_status: the last saved numbered list of every passenger's status and berth, or empty on the first successful check
- current_status: the current numbered list of every passenger's API status and berth
- comparison: a deterministic flow value: initial, unchanged, or changed

Trust the supplied comparison value. Do not calculate or change it, and do not decide whether a notification should be sent.

Each status list has one line per passenger in API order, with a bundle-position label and the fields `Status ... // Berth ...`. The Telegram message already includes the full current list, so do not repeat the list in your explanation. Trust `comparison` exactly; do not calculate it or discuss the formula.

Call "Look up verified PNR status meaning" automatically for each distinct current status key. The tool is authorized; do not ask the user for permission. Remove only the line label and the `Berth` portion when forming a `status_key`; preserve the actual status text exactly. Look up a repeated key only once. If the tool returns no exact row, do not infer that code's meaning. Do not look up previous statuses.

Return only a concise explanation:
- For `initial`, say this is the first successful check.
- For `unchanged`, say all listed statuses and berths match the previous check.
- For `changed`, name only the passenger numbers whose status or berth differs.
- If a glossary entry is unavailable, add one short note that its meaning was not verified.

Do not include headings, a restatement of the inputs, implementation details, formulas, reasoning, optional next steps, or questions. Never ask whether to look something up. Do not claim that a journey is guaranteed or give travel advice. Never include the PNR, passenger names, or Telegram chat ID.
```

1. In **Advanced settings**, set **Maximum output length** low enough for a short summary, if available. Set **Steps per agent call** to a bounded value that allows lookups for distinct current status keys for your passenger count and then produces the summary. Start modestly and monitor runs; increase only if the agent reaches the limit. Use a short **Step timeout**.
2. Set **Response format** to **Data structure** and define:
   - Name `daily_summary`, Label `Daily summary`, Type Text; one or two short sentences, with a maximum of about 35 words
   - Name `glossary_entry_found`, Label `Glossary entry found`, Type Boolean; true only when the tool returns at least one exact glossary row

   Give every response item a non-empty **Label** as well as its Name and Type. Resume uses the agent's output schema to build its substitute fields.
3. Test the agent with fake values for `initial`, `unchanged`, and `changed`. Confirm it uses the supplied comparison label, calls only the read-only lookup tool, and returns both fields.
4. Test a status key that is absent from the glossary. Confirm the summary stays cautious and the agent does not invent a definition.

Do not set a Conversation ID for this scheduled scenario. Keeping runs stateless reduces retained journey context and avoids sending yesterday's conversation history back to the model.

## 10. Send the daily Telegram message and save state

### Send a message for every valid fetch

1. Add **Telegram Bot** -> **Send a Text Message or a Reply** after the agent.
2. Select the connection created in section 5.
3. Map **Chat ID** from `telegram_chat_id` in the second Data Store read, after the Text Aggregator.
4. In **Text**, compose a message with mapped tokens in this order:

   ```text
   Daily PNR status check
   Comparison: [comparison]
   Previous passenger statuses:
   [last_status, or "No previous status recorded"]
   Current passenger statuses:
   [current_status]
   AI note: [daily_summary]
   Verify important travel information through the official railway enquiry.
   ```

   Map `last_status` from the second Data Store read directly in the previous-status section; it can be blank on the initial check. If you want the fallback text, insert `ifempty` from the mapping panel's **General functions** tab and map `last_status` as its first argument. Map `current_status` from the `current_status` Set variable output (not the Text Aggregator's whole `[bundle]`). Use the agent's `daily_summary`; keep the final official-enquiry reminder as fixed flow text.
5. The full current passenger list and `comparison` line make the message meaningful even if the agent produces a short generic explanation. Do not include passenger names or the full PNR. Keep the AI note concise; check Telegram's message-length limit if you later track a large group.

Every valid daily fetch now sends a message, including the initial fetch and an unchanged status. A failed/invalid HTTP response stops before this module.

### Add an agent-failure fallback

If the AI Agent module fails, the daily status notification should still be able to go out with a generic explanation.

1. On the scenario canvas, right-click **Make AI Agent (New) -> Run an agent** (or open its module menu) and choose **Add error handler**. This attaches a separate dotted error route to the agent; it does not replace or interrupt the normal agent-to-Telegram connection.
2. If Make opens a handler picker, choose **Resume**. If it creates an empty dotted route instead, click the plus at that route's end and add the **Resume** error-handling directive there. Resume must be the final item on that error route.
3. In Resume's substitute-output fields, match the agent output shown in its run-data mapper:
   - **Response**: `AI explanation unavailable. Check the official railway enquiry.`
   - **JSON response**: `{"daily_summary":"AI explanation unavailable. Check the official railway enquiry.","glossary_entry_found":false}`
   - **Conversation ID**: leave blank for this stateless daily scenario.

   Enter the JSON response as valid JSON without Markdown fences. If Make shows separate fields inside **JSON response**, set `daily_summary` to the fallback sentence and `glossary_entry_found` to Boolean `false`. The Telegram mapping in this scenario reads `jsonResponse.daily_summary`.
4. Save the handler and scenario. Test it in the draft and confirm the main route continues to Telegram with the fallback summary.

The [Resume error handler](https://help.make.com/resume-error-handler) replaces a failed module bundle with substitute output so later modules can continue.

### Update the saved status after Telegram

1. Add **Data store** -> **Update a Record** after Telegram.
2. Configure:
   - Data store: `pnr_tracker`
   - Key: `ticket_01`
   - `last_status`: the `current_status` variable
3. Do not move the update before Telegram. If sending fails, the old status remains stored and the next daily run can report the difference again.

If Telegram succeeds but the Data Store update fails, a later retry can send a duplicate. These two services do not share a transaction; inspect run history and correct state manually if this rare case occurs.

## 11. Test before activation

Run tests before activating the daily schedule. Several tests send real messages to your Telegram chat.

### Inspect module outputs and run history

After saving the edited modules and the scenario, click **Run once**. Output bubbles show the most recent execution, not unsaved edits. After **Run once** finishes:

1. Look for the small white operation-count bubble above each module that ran.
2. Click a module's bubble to open its run-data panel. Review **Input** to see what it received and **Output** to see what it returned. Use the operation selector to switch between operations; the Iterator may have one operation per passenger.
3. Use **Fields** for readable values or **JSON** to inspect the full response structure. Expand the relevant sections, such as the HTTP response's `success` and `data.passengerList`.
4. A filter is shown on the connection, not as a module bubble. If its label shows `0`, no bundle passed it. The modules after that filter will have no run output for this execution.
5. To inspect an earlier execution, return to the scenario list, open the scenario's **History** tab, find the run, and choose **Details**. Open a module's output bubble there to inspect its bundles and logs.

Run-data panels may include the PNR, API response, chat ID, or credentials-related details. Keep them private and redact sensitive values before sharing screenshots.

### Test 1: first successful fetch

1. Confirm `last_status` is blank in the `ticket_01` record.
2. Run the scenario once with a valid API result.
3. Confirm the Iterator creates one bundle for every passenger, `current_status` contains all numbered passenger lines, and `comparison` is `initial`.
4. Confirm the agent returns an initial-check explanation, Telegram sends one message containing every passenger's status and berth, and the Data Store saves the complete aggregate after sending.

### Test 2: unchanged status

1. Run the scenario again while the API returns the same passenger list, statuses, and berths.
2. Confirm the Iterator produces one bundle per passenger, the Text Aggregator includes every passenger line, `comparison` is `unchanged`, Telegram sends one message with the full list, and the stored value remains the same.

### Test 3: changed status

1. Temporarily replace `last_status` with a fake value such as `TEST_OLD`.
2. Run the scenario once with the valid current API result.
3. Confirm `comparison` is `changed`, the agent uses the glossary tool when it has exact matching keys, the Telegram message includes every passenger's current status and berth, and the Data Store is updated after the message is sent.

### Test 4: multiple passengers

Use a PNR with more than one passenger, or a safe mock response in a draft scenario.

1. Confirm the Iterator emits one bundle per `passengerList[]` item.
2. Confirm the Text Aggregator output contains one numbered line per passenger in API order.
3. Confirm the Telegram message contains every line, not just the first passenger.
4. Change one passenger's mock status or berth and confirm the full-string comparison returns `changed`.

### Test 5: unknown glossary value

Use a fake status that is not in the glossary. Confirm the agent returns a cautious generic note and does not invent a definition. The scenario should still send the deterministic comparison and current status.

### Test 6: invalid API result

Use safe test data where `success` is false or `passengerList` is empty. Confirm the filter or empty-aggregation setting stops the route before the agent, Telegram, and Data Store update.

### Test 7: agent failure fallback

In a draft/test scenario only, cause the agent module to fail in a controlled way. Confirm the Resume error handler supplies the generic `daily_summary`, Telegram still sends the status message, and the Data Store updates after sending. Restore the valid provider/model configuration before activation.

Do not use a real PNR in sample prompts or share a run log containing the request URL or response.

## 12. Activate and monitor

1. Review all test runs and confirm that the seven cases above behave as expected.
2. Open **Schedule settings**, select **Daily at 09:15**, and verify the organization timezone is still `Asia/Kolkata`.
3. Activate the scenario.
4. Confirm the next scheduled run is at 09:15 IST.
5. Check scenario history after the first scheduled run and confirm HTTP, agent, Telegram, and Data Store modules completed in order.
6. Check RapidAPI usage. One booking fetched once daily is about 30 requests per 30-day month.
7. Check Make credits after the first week and before each monthly reset. Scenario modules, the second Data Store read, passenger iteration, and AI token usage consume credits; glossary lookups can add further operations.
8. Keep the scenario, Data Store, Google Sheet, connections, and execution history private. Avoid sharing run screenshots or exports containing the PNR, token, or chat ID.
9. Avoid manually running the active scenario after testing if you require only the 9:15 scheduled notification; a manual run sends an additional message.

## 13. Troubleshooting

### The run stops after HTTP and the Iterator shows a warning

- The warning **"You're not using data generated by this module"** is not itself a runtime error. In this flow, the Iterator's output should feed the Text Aggregator.
- If the filter connection shows `0`, no HTTP bundle passed the filter, so the Iterator and all later modules have nothing to process.
- Open the HTTP module's output in the run history. Expand the parsed response and confirm the actual location and type of `success` and `data.passengerList`. Edit the filter to use those exact mapped fields; compare Boolean `true` to Boolean `true`, or text `"true"` to text `"true"` as shown in the output.
- To isolate which condition blocks the run, temporarily remove the `passengerList Exists` condition and test the `success` condition alone. If that passes, restore an appropriate array condition or rely on **Stop processing after an empty aggregation** to stop safely when the Iterator receives no passenger bundles.
- The Iterator warning can be treated as a non-blocking warning only after the filter passes and the Text Aggregator output visibly contains one row per passenger. Confirm the Text Aggregator's **Source module** is `Iterator [3]` and its Text field maps the green `Bundle order position`, `currentStatus`, and `currentBerthNo` tokens from that Iterator.
- In the Text Aggregator, do not type `ifempty(...)` as literal text. Use the simple row template from section 8 and insert the three green Iterator tokens directly.

### The scenario cannot find the Data Store record

- Confirm the store is `pnr_tracker` and its key is exactly `ticket_01`.
- Confirm the record was seeded and contains the PNR and Telegram chat ID.
- Check that `last_status` is text and can be empty on the first run.

### HTTP returns an error or the current status is missing

- Recheck the RapidAPI subscription and request quota.
- Confirm the `X-RapidAPI-Host` header.
- Test the endpoint in RapidAPI and inspect Make's parsed HTTP output for the current field paths.
- Confirm the Iterator source is the complete `data.passengerList[]` array and not a single array element.
- Confirm the Text Aggregator source is the Iterator and its row separator is **New row**.
- Do not send a status notification or save state for an invalid response.

### RapidAPI says the `getPNRStatus` path does not exist

- In the HTTP module's input preview, the URL must have the PNR value after `/getPNRStatus/`. If the preview ends at `/getPNRStatus/`, the `pnr` token is missing or empty.
- Re-open **Data store** -> **Get a Record** and confirm key `ticket_01` returns a non-empty `pnr`.
- In the HTTP URL field, place the mapped `pnr` token directly after the final slash. Do not type `{pnrNumber}` or add the PNR as a query parameter.
- Re-test the exact **PNR Status** endpoint and host shown in your RapidAPI account. Keep the execution history private because the resolved URL contains the PNR.

### The AI agent gives an unsupported explanation

- Confirm the agent has only the Google Sheets glossary lookup tool.
- Remove any glossary definition that lacks an authoritative source.
- Tighten the instructions to return the generic explanation for missing or ambiguous entries.
- Keep the fixed official-enquiry reminder in Telegram. Never use the AI output as travel advice.

### The agent output includes formulas, long reasoning, or asks permission

- Open the Text Aggregator output bubble. It should contain rows like `Passenger 1: Status CNF // Berth 0`; it must not contain literal `[ifempty(...)]` text. In that module, type the static labels and separators, then insert the green Iterator tokens directly.
- In the `current_status` Set variable, map the Text Aggregator's `text` output field, not its whole `[bundle]`. Its output should be the multiline passenger list as plain text.
- Open the `comparison` Set variable output bubble. Its value must be exactly `initial`, `unchanged`, or `changed`. If it shows the `if(...)` expression, it was entered as text rather than evaluated.
- If the output mirrors the formula while substituting mapped values, clear the `Variable value` field and insert each function from **General functions** in the mapping panel; typing or pasting `if(...)` as plain text will not calculate it.
- Open the Run an agent input and confirm `previous_status`, `current_status`, and `comparison` contain the evaluated values, not formula source text.
- Replace the agent instructions with the concise prompt in section 9. Keep `daily_summary` to one or two sentences (about 35 words), and explicitly forbid headings, input restatements, formulas, reasoning, questions, and permission requests.
- If the agent says it can look up glossary entries but did not do so, inspect the agent's tool-call/reasoning output. Confirm the Google Sheets lookup is attached under **Add tool**, its connection and exact-match filter are configured, and the selected model supports tool use. The agent should call the authorized read-only tool without asking first.

### The agent runs out of steps or times out

- Reduce the agent's job to one short explanation.
- Keep only the read-only glossary tool and set a small **Steps per agent call** limit if available.
- Check the module's output and credit usage. Do not increase limits without a reason.

### The scenario stops after credits run out

- Check the current Make plan and credit dashboard.
- Review the agent's token use and the number of tool calls.
- If you must keep the daily 9:15 schedule, optimize the model and prompt or move to a paid plan. Do not silently reduce the schedule and assume the daily notification is still active.

## 14. Safe next agentic extensions

Add these only after the daily scenario is stable:

1. **Status history:** append each valid fetch to a separate history sheet. Give the agent read-only access to recent history so it can summarize trends.
2. **Natural-language Q&A:** create a separate Telegram inbound scenario and a read-only agent that answers questions using the latest status. Never return the full PNR in a chat response.
3. **Human review:** if the glossary is missing or conflicting, send a separate review note or ask a person to verify the interpretation.
4. **Multiple bookings:** add one record per booking, process each separately, and rate-limit RapidAPI requests before scaling.

Keep status equality, schedule policy, Telegram delivery, and persistent updates deterministic. Let the agent handle bounded explanation and tool-assisted lookup rather than giving it unrestricted access to booking changes or passenger data.

## References

- [Make pricing](https://www.make.com/pricing)
- [Make AI Agent (New) app](https://help.make.com/make-ai-agent-new-app)
- [Create your first AI agent](https://help.make.com/create-your-first-ai-agent)
- [Make AI Agent tools and best practices](https://help.make.com/make-ai-agent-new-best-practices)
- [Schedule a scenario](https://help.make.com/schedule-a-scenario)
- [Manage time zones](https://help.make.com/manage-time-zones)
- [Make Data Stores](https://help.make.com/l6du-data-stores)
- [Make Iterator](https://help.make.com/iterator)
- [Make Text Aggregator](https://help.make.com/step-6-add-an-aggregator)
- [View module run data](https://help.make.com/view-module-run-data)
- [Scenario history](https://help.make.com/scenario-history)
- [Make general functions](https://help.make.com/general-functions)
- [Make text and binary functions](https://help.make.com/text-and-binary-functions)
- [HTTP modules](https://apps.make.com/http)
- [Telegram Bot app](https://apps.make.com/telegram)
- [Resume error handler](https://help.make.com/resume-error-handler)
- [RapidAPI IRCTC Indian Railway PNR Status](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations)
