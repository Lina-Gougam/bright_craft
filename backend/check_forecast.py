"""Hide the last 7 days, forecast them, compare with what really happened.  From backend/:  python check_forecast.py"""
import pandas as pd
from pipeline import clean, forecast
raw = clean.load_raw()
tx = clean.clean_transactions(pd.concat([raw['train'], raw['test']]))
cut = tx.date.max() - pd.Timedelta(days=7)
past = tx[tx.date <= cut]
real = tx[tx.date > cut].groupby('date').size()
t = pd.DataFrame(forecast.forecast(past)['forecast'])
t['real'] = real.values
t['error_%'] = (100 * (t.value - t.real).abs() / t.real).round(1)
t['inside_range'] = t.real.between(t.lower, t.upper)
print(t.round(0).to_string(index=False))
print('average error %:', round(t['error_%'].mean(), 1))
