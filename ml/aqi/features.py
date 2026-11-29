"""Feature engineering shared by training and live inference. Only information available at forecast time t is used
(past and current pollutants and weather, calendar). Targets are US AQI at t+24h, t+48h, t+72h."""
import numpy as np
import pandas as pd

HORIZONS = (24, 48, 72)
POLLUTANTS = ("us_aqi", "pm2_5", "pm10", "nitrogen_dioxide", "ozone", "carbon_monoxide", "sulphur_dioxide", "dust",
              "aerosol_optical_depth")
WEATHER = ("temperature_2m", "relative_humidity_2m", "dew_point_2m", "precipitation", "surface_pressure",
           "wind_speed_10m", "boundary_layer_height", "cloud_cover", "shortwave_radiation")
AQI_LAGS = (0, 1, 2, 3, 6, 12, 24, 48, 72, 168)
WINDOWS = (6, 24, 72, 168)


def build(df: pd.DataFrame, city_idx: int) -> pd.DataFrame:
    """df: hourly rows for one city, sorted by time, regular hourly index (gaps as NaN rows)."""
    df = df.set_index("time").asfreq("h")
    f = pd.DataFrame(index=df.index)
    a = df["us_aqi"]
    for L in AQI_LAGS:
        f[f"aqi_lag{L}"] = a.shift(L)
    for w in WINDOWS:
        r = a.rolling(w, min_periods=max(2, w // 2))
        f[f"aqi_mean{w}"], f[f"aqi_std{w}"], f[f"aqi_max{w}"] = r.mean(), r.std(), r.max()
    f["aqi_diff1"], f["aqi_diff24"] = a - a.shift(1), a - a.shift(24)
    for p in POLLUTANTS[1:]:
        if p in df:
            f[f"{p}_0"] = df[p]
            f[f"{p}_m24"] = df[p].rolling(24, min_periods=12).mean()
            f[f"{p}_m168"] = df[p].rolling(168, min_periods=84).mean()
    for w in WEATHER:
        if w in df:
            f[f"{w}_0"] = df[w]
            f[f"{w}_m24"] = df[w].rolling(24, min_periods=12).mean()
    if "precipitation" in df:
        f["precip_s72"] = df["precipitation"].rolling(72, min_periods=36).sum()
    if "wind_direction_10m" in df:
        rad = np.deg2rad(df["wind_direction_10m"])
        f["wind_sin"], f["wind_cos"] = np.sin(rad), np.cos(rad)
        sp = df.get("wind_speed_10m")
        if sp is not None:
            f["wind_u_m24"] = (sp * np.sin(rad)).rolling(24, min_periods=12).mean()
            f["wind_v_m24"] = (sp * np.cos(rad)).rolling(24, min_periods=12).mean()
    idx = f.index
    f["hour_sin"], f["hour_cos"] = np.sin(2 * np.pi * idx.hour / 24), np.cos(2 * np.pi * idx.hour / 24)
    f["doy_sin"], f["doy_cos"] = np.sin(2 * np.pi * idx.dayofyear / 365.25), np.cos(2 * np.pi * idx.dayofyear / 365.25)
    f["dow"] = idx.dayofweek
    f["city"] = city_idx
    for h in HORIZONS:
        f[f"target_{h}"] = a.shift(-h)
    f["month"], f["hour"] = idx.month, idx.hour
    return f.reset_index().rename(columns={"index": "time"})


def feature_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c not in ("time", "month", "hour") and not c.startswith("target_")]
