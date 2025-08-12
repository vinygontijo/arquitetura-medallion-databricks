resource "databricks_job" "beverage_etl" {
  name = "beverage-mvp-workflow"

  schedule {
    quartz_cron_expression = var.schedule_cron   # 0 0 3 * * ?
    timezone_id            = "UTC"
  }

  # ───────────── TASK 1 ─────────────
  task {
    task_key            = "ingest_raw"
    existing_cluster_id = var.cluster_id

    notebook_task {
      notebook_path = "${var.workspace_path}/01_ingest_raw.py"
    }
  }

  # ───────────── TASK 2 ─────────────
  task {
    task_key            = "dim_model"
    existing_cluster_id = var.cluster_id

    notebook_task {
      notebook_path = "${var.workspace_path}/02_dimensional_model.py"
    }

    depends_on {           # ← bloco, não atributo
      task_key = "ingest_raw"
    }
  }

  # ───────────── TASK 3 ─────────────
  task {
    task_key            = "aggregations"
    existing_cluster_id = var.cluster_id

    notebook_task {
      notebook_path = "${var.workspace_path}/03_aggregations_kpis.py"
    }

    depends_on {
      task_key = "dim_model"
    }
  }
}

output "job_id" {
  value = databricks_job.beverage_etl.id
}
