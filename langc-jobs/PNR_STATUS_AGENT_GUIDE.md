# Train PNR Status Agent (n8n, RapidAPI, and Telegram)

This document records the working single-booking workflow as configured in n8n Cloud. The AI Agent runs on a schedule, calls an n8n tool to check the PNR, compares the result with the saved status, sends a Telegram message only when the status changes, and saves the new status.

This guide assumes:

- You already have an n8n Cloud account/trial.
- The RapidAPI subscription for **IRCTC Indian Railway PNR Status** is active.
- You are tracking one booking, with internal ID `ticket_01`.
- You want one-to-one Telegram notifications to your own chat.

The 14-day n8n Cloud trial and third-party API free quotas can expire or change. Check each service's current limits before relying on scheduled runs.

## 1. Workflow overview

The main workflow is:

```text
Schedule Trigger -> AI Agent
                      |-> Call "Tool - Check PNR"
                      |-> Call "Tool - Send Telegram Update" (only after a change)
                      `-> Call "Tool - Save PNR Status"
```

The three tool workflows are selected from the database using **Call n8n Workflow Tool**. Each called workflow must start with **When Executed by Another Workflow** and be published/active so the parent can execute it.

The current configuration tracks one booking with the internal ID `ticket_01`. The PNR stays in the Data Table and in the PNR-check subworkflow; the Agent receives the internal tracking ID and status fields.

## 2. Prepare the services

### 2.1 Confirm the RapidAPI PNR request

1. Open the [RapidAPI listing](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations) and sign in.
2. If prompted, subscribe to the plan you intend to use and confirm its request quota and billing terms.
3. In the endpoint list on the left, select **PNR Status**. The shared link may initially select **Trains Between Stations**, which is a different operation.
4. Confirm that the method is `GET` and the PNR path parameter is named `pnrNumber`. The expected endpoint is:

   ```text
   GET https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/{pnrNumber}
   ```

5. Enter your own 10-digit PNR in RapidAPI's `pnrNumber` field and select **Test Endpoint**.
6. Confirm the response is successful. Open the returned JSON and verify that it contains:
   - `success`
   - `data.passengerList`
   - `data.passengerList[0].currentStatus`
   - `data.passengerList[0].currentBerthNo`
7. Confirm the host displayed in the request is `irctc-indian-railway-pnr-status.p.rapidapi.com`. If RapidAPI shows a different host or response schema, use the values it actually displays and update the n8n expressions accordingly.

Do not paste your PNR or RapidAPI key into this guide, screenshots, or chat. The PNR response contains personal journey data. RapidAPI is a third-party source; verify important travel information using an official railway enquiry.

### 2.2 Create the Telegram bot and test recipient

1. Open Telegram and search for **@BotFather**.
2. Open the verified BotFather chat and send `/newbot`.
3. Follow its prompts:
   - Enter a display name for the bot.
   - Enter a unique username ending in `bot`.
4. BotFather returns an access token. Copy it to a private password manager; do not share it.
5. Open the `t.me` link for the new bot from the Telegram account that should receive alerts.
6. Press **Start** or send `/start`. Telegram bots cannot begin a private conversation with you until you start the bot.

### 2.3 Create n8n credentials

Create credentials before building the tool workflows so the nodes can select them.

**RapidAPI credential**

1. In n8n, open **Credentials** from the left navigation.
2. Select **Create Credential** and search for **Header Auth**.
3. Set the header name to `X-RapidAPI-Key`.
4. Paste the RapidAPI key into the value field and save the credential as `RapidAPI PNR key`.

The host is not a secret. Add it as a normal request header on the HTTP Request node.

**Telegram credential**

1. In n8n, choose **Create Credential** and search for **Telegram API**.
2. Paste the BotFather token into the **Access Token** field.
3. Save the credential as `Telegram PNR bot`.

**Groq credential**

1. Sign in to the [Groq console](https://console.groq.com/).
2. Open **API Keys**, create a key, and copy it privately.
3. In n8n, choose **Create Credential** and search for **Groq API**.
4. Paste the key and save the credential as `Groq PNR Agent`.

Groq's free limits and available models may change. Choose a model currently available in the Groq Chat Model node and capable of tool calling.

### 2.4 Get the Telegram chat ID and verify sending

The Telegram bot token identifies the bot; the chat ID identifies where to send the message.

1. In n8n, select **Workflows** → **Create Workflow** and name it `Temporary - Get Telegram Chat ID`.
2. Add a **Telegram Trigger** node.
3. Select the `Telegram PNR bot` credential and choose **Message** as the event.
4. Click **Test workflow** (or **Listen for test event**).
5. In Telegram, send `/start` or another message to your bot.
6. In the trigger output, expand `message` → `chat` and copy `id`. This is the private Chat ID.
7. Stop the test and deactivate/delete this temporary workflow. The final tracking workflow sends outbound messages and does not need a Telegram Trigger.
8. Create another temporary workflow named `Temporary - Test Telegram Send`.
9. Add a **Telegram** node, choose the `Telegram PNR bot` credential, set **Resource** to **Message**, and **Operation** to **Send Message**.
10. Enter the copied Chat ID and text `PNR tracker test`, then select **Execute step**.
11. Confirm the message arrives in Telegram. Delete or deactivate the temporary test workflow when done.

Keep the Chat ID handy for the Data Table row.

### 2.5 Record the RapidAPI response fields

The latest working response for this setup has `success` at the top level and passenger status fields under `data.passengerList`. In particular, the working mapping uses `currentStatus` and `currentBerthNo` for the first passenger. The Edit Fields mapping later in this guide matches that response. If your RapidAPI test response differs, use its actual JSON names instead.

## 3. Create and seed the Data Table

1. In n8n's left navigation, open **Data Tables**.
2. Select **Create Data Table**.
3. Enter `pnr_tracker` as the table name.
4. Add the following columns. Use **String** for the PNR; don't use Number, because a PNR can have leading zeroes.

| Column | Type | Purpose |
| --- | --- | --- |
| `tracking_id` | String | Internal ID passed to tools, e.g. `ticket_01` |
| `pnr` | String | The 10-digit PNR |
| `telegram_chat_id` | String | Destination chat ID from the Telegram Trigger |
| `last_status` | String | Last successfully saved status; leave blank for first run |

5. In the new table, choose **Add row** (or the equivalent row-creation action).
6. Enter one row:
   - `tracking_id`: `ticket_01`
   - `pnr`: your 10-digit PNR
   - `telegram_chat_id`: the Chat ID obtained in section 2.4
   - `last_status`: leave empty
7. Save the row. The Check PNR tool reads it; the Save PNR Status tool updates `last_status`.

## 4. Tool workflow: `Tool - Check PNR`

### Workflow structure

```text
When Executed by Another Workflow
  -> Get row(s) from pnr_tracker
  -> HTTP Request (RapidAPI PNR Status)
  -> Edit Fields (Fields to Set)
```

### Create the workflow and configure its trigger

1. In **Workflows**, select **Create Workflow** and name it `Tool - Check PNR`.
2. On the canvas, select **Add first step**, search for **When Executed by Another Workflow**, and add it.
3. In the trigger's **Parameters**, set **Input data mode** to **Define using fields below**.
4. Add an input named `tracking_id` with type **String**.
5. Save the workflow.

### Get the PNR row

1. Add a **Data Table** node after the trigger.
2. Select table `pnr_tracker`, resource **Row**, operation **Get** (the UI may label it **Get row(s)**).
3. Add a filter:
   - Column: `tracking_id`
   - Condition: **Equals**
   - Value: expression referencing the trigger input:

     ```text
     {{ $('When Executed by Another Workflow').item.json.tracking_id }}
     ```

4. Set the result limit to one row. Rename this node `Get row(s)` if you want the expressions below to match exactly.

### Configure the HTTP Request

1. Add an **HTTP Request** node after `Get row(s)`.
2. Configure it as follows:

   - Method: `GET`
   - URL (Expression):

     ```text
     {{ 'https://irctc-indian-railway-pnr-status.p.rapidapi.com/getPNRStatus/' + $json.pnr }}
     ```

   - Authentication: **Generic Credential Type** -> **Header Auth** -> select `RapidAPI PNR key`.
   - Under **Send Headers**, add `X-RapidAPI-Host` with value `irctc-indian-railway-pnr-status.p.rapidapi.com`.
   - Response format: JSON
3. Save the node.

The latest working response has a `success` field and passenger data under `data.passengerList`. Confirm the actual field names in the successful HTTP Request output if the provider changes its response.

### Configure Edit Fields

1. Add an **Edit Fields** node after the HTTP Request node.
2. Set **Mode** to **Manual Mapping**.
3. Under **Fields to Set**, add the four fields and expressions below. The Data Table node in the screenshot is named `Get row(s)`; if yours differs, update the expression to match its exact name.

| Output field | Expression |
| --- | --- |
| `tracking_id` | `{{ $('When Executed by Another Workflow').item.json.tracking_id }}` |
| `previous_status` | `{{ $('Get row(s)').first().json.last_status }}` |
| `current_status` | `{{ $json.data.passengerList[0].currentStatus }}//{{ $json.data.passengerList[0].currentBerthNo }}` |
| `success` | `{{ $json.success === true }}` |

The current status expression stores the first passenger's current status and berth number in one string, separated by `//`. It matches the response columns shown in the latest successful setup. If the booking has multiple passengers and you want to track all of them, change this expression to aggregate every item in `passengerList`.

4. Keep **Include Other Input Fields** disabled. This makes the tool return only the four mapped fields instead of passing the PNR and the full API response to the Agent.
5. Save the workflow.

The first check normally returns `previous_status` as null/empty because the Data Table starts with no saved status. That is expected. `current_status` must be non-empty and `success` must be true before the Agent saves or sends anything.

## 5. Tool workflow: `Tool - Save PNR Status`

### Workflow structure

```text
When Executed by Another Workflow
  -> Update matching row in pnr_tracker
```

1. In **Workflows**, select **Create Workflow** and name it `Tool - Save PNR Status`.
2. Add **When Executed by Another Workflow** as the first node.
3. Set **Input data mode** to **Define using fields below**.
4. Define these String inputs:
   - `tracking_id`
   - `new_status`
5. Add a **Data Table** node after the trigger, select `pnr_tracker`, resource **Row**, and operation **Update** (may appear as **Update row(s)**).
6. Add a match condition where:
   - Column: `tracking_id`
   - Condition: **Equals**
   - Value (Expression):

     ```text
     {{ $('When Executed by Another Workflow').item.json.tracking_id }}
     ```

7. Under the fields to update, map `last_status` to (Expression):

   ```text
   {{ $('When Executed by Another Workflow').item.json.new_status }}
   ```

8. Save the workflow. This tool must return its final node output so the Agent can tell the update completed.

## 6. Tool workflow: `Tool - Send Telegram Update`

### Workflow structure

```text
When Executed by Another Workflow
  -> Get matching row from pnr_tracker
  -> Telegram: Message -> Send Message
```

1. In **Workflows**, select **Create Workflow** and name it `Tool - Send Telegram Update`.
2. Add **When Executed by Another Workflow** as the first node.
3. Set **Input data mode** to **Define using fields below**.
4. Define these String inputs:
   - `tracking_id`
   - `previous_status`
   - `new_status`
5. Add a **Data Table** node to get the `pnr_tracker` row matching the trigger's `tracking_id`. Use this condition:
   - Column: `tracking_id`
   - Condition: **Equals**
   - Value (Expression):

     ```text
     {{ $('When Executed by Another Workflow').item.json.tracking_id }}
     ```

   Limit the result to one row and name the node `Get row(s)`.
6. Add a **Telegram** node after the Data Table node with:
   - Resource: **Message**
   - Operation: **Send Message**
   - Credential: `Telegram PNR bot`
   - Chat ID: use an expression to select `telegram_chat_id` from the Data Table row, for example:

     ```text
     {{ $('Get row(s)').first().json.telegram_chat_id }}
     ```

   - Text: set the field to Expression and build a message from the trigger's old/new status and, optionally, the last four PNR digits. For the node names used in this guide, an example is:

     ```text
     {{ 'PNR ending ' + String($('Get row(s)').first().json.pnr).slice(-4) + ' changed from ' + $('When Executed by Another Workflow').first().json.previous_status + ' to ' + $('When Executed by Another Workflow').first().json.new_status + '. Check the official railway enquiry for details.' }}
     ```
7. In **Additional Fields**, turn off the n8n attribution if you don't want “This message was sent automatically with n8n” appended.
8. Save the workflow. Confirm the Telegram node is the final node so its result is returned to the Agent.

Example message:

```text
Train booking status changed from WL 12 to CNF. Check the official railway enquiry for details.
```

Do not include passenger names or the full PNR in the message.

## 7. Main workflow: `PNR Status Agent`

### Trigger and Agent

1. In **Workflows**, select **Create Workflow** and name it `PNR Status Agent`.
2. Select **Add first step**, search for **Schedule Trigger**, and add it.
3. Set the interval to match your RapidAPI quota. For example, every 8 hours is about 90 checks per 30-day month for one booking, before manual tests.
4. Set the workflow timezone, for example `Asia/Kolkata` if that is your local timezone. Save the trigger.
5. Add an **AI Agent** node and connect the Schedule Trigger's normal output to the Agent's normal input.
6. In the AI Agent's prompt field, choose **Define below** and enter a fixed instruction for `ticket_01`, such as:

   ```text
   Check the booking with tracking_id ticket_01.

   Call the Check PNR tool exactly once. If success is not true or current_status is null or empty, stop without sending a message or saving a status.
   If previous_status is null or empty, call Save PNR Status with tracking_id and current_status as new_status. Do not send a message on this first check.
   If previous_status equals current_status, do nothing.
   If the status changed, call Send Telegram Update with the exact tracking_id, previous_status, and current_status as new_status from the Check PNR result. Only after the Telegram tool succeeds, call Save PNR Status with the same tracking_id and current_status as new_status.
   Never invent a status. Do not include the full PNR or passenger names.
   ```

7. Click the Agent's **Chat Model** connector (or the **+ Chat Model** button below the Agent) and add **Groq Chat Model**.
8. Select the `Groq PNR Agent` credential and an available tool-calling model. Set a low temperature if the option appears.
9. Save the workflow.

### Connect the three tools

For each tool, use the Agent's **Tool** connector; don't wire these as ordinary sequential nodes:

1. Click the **+** at the Agent's **Tool** connector.
2. Search for **Call n8n Workflow Tool** and add it.
3. Set **Source** to **Database**, then select the matching subworkflow under **Workflow**.
4. If its **Workflow Inputs** don't appear, save the subworkflow, then use the three-dot menu beside **Workflow Inputs** and choose **Refresh**.
5. Set its description and input mappings as shown below.

#### Check PNR tool

1. Select `Tool - Check PNR` as the workflow.
2. Set the Description to:

  ```text
  Check the current status for a tracking ID and return only the status summary.
  ```

3. Keep `tracking_id` fixed to `ticket_01`, as in the latest working screenshot. Do not click the AI/sparkle control for this input. This is a single-booking scheduled workflow, so the Agent doesn't need to choose an ID.

#### Send Telegram tool

1. Add another **Call n8n Workflow Tool** through the Agent's **Tool** connector and select `Tool - Send Telegram Update`.
2. Set the Description to:

   ```text
   Send one Telegram notification for a confirmed status change. Do not send if the status has not changed.
   ```

3. In **Workflow Inputs**, click the AI/sparkle control for each field. Confirm n8n displays **Defined by agent**, then enter these descriptions:
   - `tracking_id`: `The tracking ID that was checked`
   - `previous_status`: `The previous status exactly as returned by the Check PNR tool`
   - `new_status`: `The current status exactly as returned by the Check PNR tool`

#### Save status tool

1. Add another **Call n8n Workflow Tool** through the Agent's **Tool** connector and select `Tool - Save PNR Status`.
2. Set the Description to:

   ```text
   Save the successfully checked current status for this tracking ID. On a status change, call this only after the Telegram tool succeeds.
   ```

3. Click the AI/sparkle control for each **Workflow Input**. Confirm n8n displays **Defined by agent**, then enter these descriptions:
   - `tracking_id`: `The tracking ID that was checked`
   - `new_status`: `The current status exactly as returned by the Check PNR tool`

The phrase **Defined by agent** means n8n lets the model fill that tool input from the prompt and previous tool results. It is appropriate for the send/save values because they come from the Check PNR result. Keep the Check PNR `tracking_id` fixed for this single booking.

## 8. Publish and run

1. Open `Tool - Check PNR`, save it, and select **Publish** (or turn on **Active**, depending on the n8n UI).
2. Repeat for `Tool - Save PNR Status` and `Tool - Send Telegram Update`.
3. Open `PNR Status Agent`, save it, and select **Publish**. A published parent is also required for its schedule to run.
4. While still in the parent workflow editor, click **Execute workflow** on the canvas. Do not click **Execute step** on the Call Check PNR tool if you want the Agent to decide whether to call the other tools.
5. Open the execution and inspect the **AI Agent** and tool nodes. The first successful run should behave as follows:
   - Check PNR returns `success: true`, a non-empty `current_status`, and null/empty `previous_status`.
   - Save PNR Status writes the first value to `last_status`.
   - Send Telegram Update does not run; there is no change to announce.
6. Run the parent workflow once more. If the status is unchanged, it should not send a Telegram message or update the saved status.
7. To test the complete notification branch before a real status change, first confirm the direct Telegram test in section 2.4 worked. Then:
   - Temporarily set `ticket_01.last_status` in `pnr_tracker` to a clearly fake value such as `TEST_OLD`.
   - Click **Execute workflow** on the parent canvas. The Agent should check the PNR, send a message showing `TEST_OLD` and the real current status, then save the real current status.
   - Confirm the table now contains the real current status. If the Telegram tool failed and the status was not saved, restore the correct current status manually before reactivating the schedule.
8. After tests pass, keep `PNR Status Agent` published so its Schedule Trigger runs automatically. Check RapidAPI usage after the first few scheduled runs and reduce the frequency if needed.

## 9. Troubleshooting

### `Workflow is not active and cannot be executed`

Open the named tool subworkflow, save it, and publish/activate it. Database-backed Call n8n Workflow Tool nodes need the called workflow to be available for execution. Then save the parent workflow and retry.

### Check tool succeeds but `current_status` is null

Open the Check PNR subexecution and inspect the HTTP Request node's JSON output. Confirm the response has `data.passengerList[0].currentStatus` and `data.passengerList[0].currentBerthNo`. Update the Edit Fields expression if the API response field names differ.

### Only the Check tool runs

The tools are Agent choices, not normal sequential nodes. Running **Execute step** on the Call Check PNR tool runs only that tool. Run the parent `PNR Status Agent` workflow to exercise the Agent. The Telegram tool should not run on the initial baseline or when the status hasn't changed.

### Credentials and privacy

Keep RapidAPI and Groq keys and the Telegram bot token in n8n credentials. Restrict access to the n8n project and avoid sharing execution screenshots containing the PNR, tokens, or passenger details. Execution history may contain API request data, so check the workflow's execution-data retention settings.

## References

- [RapidAPI listing](https://rapidapi.com/amiteshgupta/api/irctc-indian-railway-pnr-status/playground/Trains%20Between%20Stations)
- [n8n Call n8n Workflow Tool](https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.toolworkflow/)
- [n8n Telegram node](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.telegram/)
- [n8n Schedule Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/)
- [Telegram Bot API](https://core.telegram.org/bots/api)
