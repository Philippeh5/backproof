# Changelog

## 0.6.0
- `optimize`, `walk-forward` and `overfit` run strategies on several markets (`--symbols`); the web page offers them too.

## 0.5.0
- Ratios are annualised from the dates (`periods_per_year: "auto"`).
- The full battery applies to several markets; checks with nothing to test show N/A.
- `overfitting` fails only when the choice is unreliable and often loses on unused data.

## 0.4.0
- `garch`, `hedge`, strategies on several markets.

## 0.3.0
- `overfit`, `ml-cv`, `cointegration`, `portfolio`; overfitting check in `validate`.

## 0.2.0
- Intraday data, stops and targets replayed on finer bars, walk-forward machine learning, local web page.

## 0.1.0
- First release: backtester, validation battery, quantitative tools, command line.
