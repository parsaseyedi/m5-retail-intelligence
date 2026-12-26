## Data Acquisition

This project uses the publicly available [M5 Forecasting – Accuracy dataset](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data), which contains historical Walmart sales, product prices, and calendar information.

To reproduce the project, download the dataset from Kaggle and place the following files in `data/raw/`:

- `calendar.csv`
- `sell_prices.csv`
- `sales_train_evaluation.csv`

The dataset covers 1,941 days of historical sales, with calendar information extending to 1,969 days.

The original dataset is not distributed with this repository. A small synthetic dataset is included in `data/fixtures/` for automated testing and validation.

Access to and use of the original dataset are subject to Kaggle's applicable competition terms. The repository's source-code licensing does not extend to the dataset.
