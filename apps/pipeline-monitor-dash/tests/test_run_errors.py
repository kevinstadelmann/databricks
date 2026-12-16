from run_errors import clean_log, extract_from_logs, extract_from_trace, summarize_task_error

# Shape of a real dbt_task failure (profile/target mismatch), incl. lost ESC chars.
DBT_FATAL = """
+ dbt deps --target=dev
[0m08:26:04  Running with dbt=1.12.7
[0m08:26:05  Up to date!

+ dbt build --target=dev
[0m08:26:07  Running with dbt=1.12.7
[0m08:26:07  [[31mERROR[0m]: Encountered an error:
Runtime Error
  The profile 'shop_analytics' does not have a target named 'dev'. The valid target names for this profile are:
   - databricks_cluster
"""

DBT_MODEL_FAILURE = """
08:30:01  1 of 3 START sql table model shop.orders ......... [RUN]
08:30:05  1 of 3 ERROR creating sql table model shop.orders  [ERROR in 4.1s]
08:30:06  Finished running 3 table models in 0 hours 0 minutes and 6.00 seconds (6.00s).
08:30:06
08:30:06  Completed with 1 error, 0 partial successes, and 0 warnings:
08:30:06
08:30:06    Database Error in model orders (models/orders.sql)
  [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column with name `amount` cannot be resolved.
08:30:06
08:30:06  Done. PASS=2 WARN=0 ERROR=1 SKIP=0 TOTAL=3
"""

PY_TRACE = """Traceback (most recent call last):
  File "/Workspace/src/crawlers/sharedmobility.py", line 120, in <module>
    main()
  File "/Workspace/src/crawlers/sharedmobility.py", line 99, in fetch
    raise RuntimeError(msg)
RuntimeError: free_bike_status returned 503 after 3 attempts"""


def test_clean_log_strips_ansi_and_timestamps():
    assert clean_log("[0m08:26:07  [[31mERROR[0m]: boom") == "[ERROR]: boom"


def test_dbt_fatal_error():
    msg = extract_from_logs(DBT_FATAL)
    assert "Runtime Error" in msg
    assert "does not have a target named 'dev'" in msg
    assert "+ dbt" not in msg


def test_dbt_model_failure_from_run_summary():
    msg = extract_from_logs(DBT_MODEL_FAILURE)
    assert "Database Error in model orders" in msg
    assert "cannot be resolved" in msg
    assert "PASS=" not in msg


def test_nothing_recognizable():
    assert extract_from_logs("all good\njust info") is None


def test_python_exception_line():
    assert extract_from_trace(PY_TRACE) == "RuntimeError: free_bike_status returned 503 after 3 attempts"


def test_prefers_dbt_log_over_generic_exit_status():
    e = summarize_task_error("dbt_build", error="Command 'dbt build' returned non-zero exit status 2.", logs=DBT_FATAL)
    assert "does not have a target named 'dev'" in e.summary
    assert "non-zero exit status" in e.detail


def test_unescapes_literal_newlines():
    assert summarize_task_error("t", error="line one\\nline two").summary == "line one\nline two"


def test_specific_error_used_as_is():
    e = summarize_task_error("crawl", error="RuntimeError: feed returned 503", error_trace=PY_TRACE)
    assert e.summary == "RuntimeError: feed returned 503"


def test_falls_back_to_state_message():
    assert summarize_task_error("t", state_message="Cluster terminated: spot instance lost").summary == (
        "Cluster terminated: spot instance lost"
    )
