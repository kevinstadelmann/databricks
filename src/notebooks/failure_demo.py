# Databricks notebook source
# MAGIC %md
# MAGIC # Failure demo
# MAGIC
# MAGIC Fails **on purpose**, to check how the pipeline-monitor apps show a failed Python task.
# MAGIC The `step` parameter picks what this run of the notebook does:
# MAGIC
# MAGIC - `prepare`: succeeds (builds a small sample)
# MAGIC - `validate`: raises a data-quality error, like a real check would
# MAGIC - `publish`: never runs, because `validate` fails before it

# COMMAND ----------

dbutils.widgets.text("step", "validate")
step = dbutils.widgets.get("step")
print(f"step: {step}")

# COMMAND ----------

orders = spark.createDataFrame(
    [(1, "CH", 120.0), (2, "CH", None), (3, "DE", -15.0), (4, "CH", 80.5)],
    "order_id int, country string, amount double",
)
print(f"{orders.count()} sample orders")

# COMMAND ----------


class DataQualityError(Exception):
    """A data-quality check failed."""


def check_amounts(df) -> None:
    missing = df.filter("amount is null").count()
    negative = df.filter("amount < 0").count()
    if missing or negative:
        raise DataQualityError(
            f"orders.amount failed validation: {missing} null and {negative} negative value(s) "
            f"in {df.count()} rows (order_id {[r.order_id for r in df.filter('amount is null or amount < 0').collect()]})"
        )


if step == "validate":
    check_amounts(orders)
elif step == "publish":
    print("would publish the orders now")
else:
    print("prepared")
