import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

with DAG(
    dag_id="activity_training",
    start_date=pendulum.datetime(2025, 1, 1, tz="UTC"),
    schedule=None,
) as dag:
    BashOperator(
        task_id="train_evaluate_and_track",
        bash_command="cd /opt/airflow && python train.py",
    )
