import os

os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")

import mlflow
from sklearn.datasets import load_iris
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split


def main():
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment("activity-training")
    x, y = load_iris(return_X_y=True)
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, random_state=42, stratify=y
    )
    with mlflow.start_run():
        model = LogisticRegression(max_iter=300).fit(x_train, y_train)
        score = f1_score(y_test, model.predict(x_test), average="macro")
        mlflow.log_params({"dataset": "sklearn-iris", "random_state": 42})
        mlflow.log_metric("f1_macro", score)
        print(f"F1 macro: {score:.3f}")
        if score < 0.85:
            raise RuntimeError("Model failed the F1 quality gate")
        mlflow.sklearn.log_model(model, name="model")


if __name__ == "__main__":
    main()
