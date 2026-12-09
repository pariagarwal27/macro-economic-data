Windows sign-in startup

Reuse the existing current-user MacroEconomyLocalDashboard task. Start hidden at sign-in with the verified production build, dashboard, release collector and calendar collector. Release collection refreshes current NFP predictions each minute.

1. Replace the development launcher with a single-instance production runner. Validate Node/build paths. A busy dashboard port must not suppress workers. Retry after supervisor failures.
2. Retain production worker restart supervision. Add a workers-only option for the occupied-port case and bind the automatically started web server to loopback.
3. Update the task installer with an explicit working directory, hidden execution, no time limit, battery support and retries. Back up existing task XML; retain the user-level sign-in trigger.
4. Validate paths and scripts, register and test the actual task. Verify task state, child workers, dashboard and forecast. Do not reboot or sign the user out.
