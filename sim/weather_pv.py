"""Chennai weather & pvlib solar generation profiles."""
from __future__ import annotations

import httpx
import numpy as np
import pandas as pd
import pvlib

CHENNAI_LAT = 13.0850
CHENNAI_LON = 80.2101
CHENNAI_TZ = "Asia/Kolkata"


def fetch_chennai_weather(start_date: str, end_date: str, timeout: float = 8.0) -> pd.DataFrame:
    """Fetch hourly weather from Open-Meteo archive API, falling back to realistic Chennai synthetic weather."""
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": CHENNAI_LAT,
        "longitude": CHENNAI_LON,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m,relative_humidity_2m,shortwave_radiation,cloud_cover",
        "timezone": "UTC",
    }
    try:
        resp = httpx.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()["hourly"]
        df = pd.DataFrame({
            "ts": pd.to_datetime(data["time"], utc=True),
            "temp_c": data["temperature_2m"],
            "rh": data["relative_humidity_2m"],
            "ghi": data["shortwave_radiation"],
            "cloud": data["cloud_cover"],
        })
        return resample_weather_15min(df)
    except Exception:
        return generate_synthetic_chennai_weather(start_date, end_date)


def generate_synthetic_chennai_weather(start_date: str, end_date: str, seed: int = 42) -> pd.DataFrame:
    """Deterministic Chennai summer/monsoon 15-min weather series."""
    rng = np.random.default_rng(seed)
    start = pd.Timestamp(start_date, tz="UTC")
    end = pd.Timestamp(end_date, tz="UTC") + pd.Timedelta(days=1) - pd.Timedelta(minutes=15)
    idx = pd.date_range(start, end, freq="15min")

    # Local IST hour (UTC+5.5)
    ist_hour = ((idx.hour + idx.minute / 60.0) + 5.5) % 24.0
    doy = idx.dayofyear.to_numpy()

    # Chennai seasonal ambient: peaks May-June (~38-41C), cooler Dec-Jan (~28-31C)
    seasonal = 32.0 + 5.0 * np.sin(2 * np.pi * (doy - 60) / 365.0)
    diurnal = 5.5 * np.sin(2 * np.pi * (ist_hour - 9.0) / 24.0)
    noise = rng.normal(0, 0.4, size=len(idx))
    temp_c = np.clip(seasonal + diurnal + noise, 22.0, 44.0)

    rh = np.clip(72.0 - 1.8 * (temp_c - 30.0) + rng.normal(0, 2.0, size=len(idx)), 35.0, 95.0)
    cloud = np.clip(20.0 + 35.0 * (np.sin(2 * np.pi * (doy - 280) / 365.0) > 0.3) + rng.normal(0, 8.0, size=len(idx)), 0.0, 100.0)

    # Clear-sky GHI via pvlib
    loc = pvlib.location.Location(CHENNAI_LAT, CHENNAI_LON, tz="UTC")
    cs = loc.get_clearsky(idx)
    ghi = cs["ghi"].to_numpy() * (1.0 - 0.65 * (cloud / 100.0))
    ghi = np.clip(ghi, 0.0, 1100.0)

    return pd.DataFrame({
        "ts": idx,
        "temp_c": np.round(temp_c, 2),
        "rh": np.round(rh, 1),
        "ghi": np.round(ghi, 1),
        "cloud": np.round(cloud, 1),
    })


def resample_weather_15min(df: pd.DataFrame) -> pd.DataFrame:
    df = df.set_index("ts").resample("15min").interpolate("linear").reset_index()
    return df


def compute_pv_profile(weather_df: pd.DataFrame, installed_kw: float = 1.0) -> np.ndarray:
    """Compute AC PV output (kW) per 15-min step for 1 kWDC rooftop array in Chennai."""
    if installed_kw <= 0:
        return np.zeros(len(weather_df), dtype=float)
    ghi = weather_df["ghi"].to_numpy(dtype=float)
    temp_c = weather_df["temp_c"].to_numpy(dtype=float)
    # PVWatts-like cell temp & derate
    t_cell = temp_c + 0.03 * ghi
    eff = 0.84 * (1.0 - 0.004 * np.maximum(0.0, t_cell - 25.0))
    ac_kw = installed_kw * (ghi / 1000.0) * eff
    return np.clip(ac_kw, 0.0, installed_kw)
