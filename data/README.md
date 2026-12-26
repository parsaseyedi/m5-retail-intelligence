# Data acquisition

Download the M5 Forecasting - Accuracy competition files from [Kaggle](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data) after accepting applicable terms. Extract the original CSVs into `data/raw/`. The loader uses `calendar.csv`, `sell_prices.csv` and `sales_train_evaluation.csv`. Keep the validation file and sample submission if downloaded, but do not append overlapping training data. The observed sales end at d_1941; the calendar continues through d_1969.

Do not commit the downloaded files, generated row-level predictions, database dumps or credentials. The small synthetic fixture in `data/fixtures/` is separate from the competition data. Review competition terms before publishing derived results; a source-code license does not license the dataset.
