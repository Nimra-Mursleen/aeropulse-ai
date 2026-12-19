"""
ML flight delay predictor & fast precomputed historical statistics engine.

Loads the trained scikit-learn MLPClassifier + encoders + scaler from ../models
and precomputed aggregates from ../data/stats.json (instant startup).
"""
import json
import os
from datetime import datetime
from typing import Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from .air_data import get_airline_name, get_airport_info
from .paths import get_base_dir

BASE_DIR = get_base_dir()
MODEL_DIR = os.path.join(BASE_DIR, "models")
STATS_PATH = os.path.join(BASE_DIR, "data", "stats.json")

DELAY_LABELS = {
    "weather_delay": "Weather",
    "carrier_delay": "Carrier / Ops",
    "late_aircraft_delay": "Late Aircraft",
    "nas_delay": "Air Traffic (NAS)",
    "security_delay": "Security",
}

TIME_SLOTS = ["06:00", "09:00", "12:00", "15:00", "18:00", "21:00"]


class FlightPredictor:
    def __init__(self):
        self.model = None
        self.le_carrier = None
        self.le_origin = None
        self.le_dest = None
        self.scaler = None
        self.stats: Dict = {}
        self.model_loaded = False
        self.model_type = "Unknown"
        self.load_error: Optional[str] = None

        self._load_models()
        self._load_stats()

    def _load_models(self):
        try:
            self.model = joblib.load(os.path.join(MODEL_DIR, "flight_delay_model.pkl"))
            self.le_carrier = joblib.load(os.path.join(MODEL_DIR, "le_carrier.pkl"))
            self.le_origin = joblib.load(os.path.join(MODEL_DIR, "le_origin.pkl"))
            self.le_dest = joblib.load(os.path.join(MODEL_DIR, "le_dest.pkl"))
            self.scaler = joblib.load(os.path.join(MODEL_DIR, "scaler.pkl"))
            self.model_type = type(self.model).__name__
            self.model_loaded = True
        except Exception as e:
            self.load_error = str(e)
            self.model_loaded = False

    def _load_stats(self):
        if os.path.exists(STATS_PATH):
            with open(STATS_PATH, "r", encoding="utf-8") as f:
                self.stats = json.load(f)
        else:
            self.stats = {}

    @property
    def stats_loaded(self) -> bool:
        return bool(self.stats)

    def get_airlines(self) -> List[Dict]:
        codes = sorted(list(self.le_carrier.classes_)) if self.le_carrier is not None else []
        summary_map = {a["code"]: a for a in self.stats.get("airlines_summary", [])}
        return [
            {
                "code": c,
                "name": get_airline_name(c),
                "delay_rate": summary_map.get(c, {}).get("delay_rate"),
                "avg_delay": summary_map.get(c, {}).get("avg_delay"),
                "flights": summary_map.get(c, {}).get("flights"),
            }
            for c in codes
        ]

    def get_airports(self, kind: str = "origin") -> List[Dict]:
        enc = self.le_origin if kind == "origin" else self.le_dest
        codes = sorted(list(enc.classes_)) if enc is not None else []
        airport_stats = self.stats.get("airports_summary", {})
        result = []
        for c in codes:
            info = get_airport_info(c)
            st = airport_stats.get(c, {})
            info["delay_rate"] = st.get("delay_rate")
            info["flights"] = st.get("flights")
            result.append(info)
        return result

    def get_distance(self, origin: str, dest: str) -> float:
        key = f"{origin}-{dest}"
        dists = self.stats.get("route_distances", {})
        if key in dists:
            return float(dists[key])
        rev_key = f"{dest}-{origin}"
        if rev_key in dists:
            return float(dists[rev_key])
        # Approximate using coordinates if known
        o = get_airport_info(origin)
        d = get_airport_info(dest)
        if o["lat"] is not None and d["lat"] is not None:
            r = 3958.8  # miles
            lat1, lon1 = np.radians([o["lat"], o["lon"]])
            lat2, lon2 = np.radians([d["lat"], d["lon"]])
            dlat, dlon = lat2 - lat1, lon2 - lon1
            a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
            return round(float(2 * r * np.arcsin(np.sqrt(a))), 1)
        return 1000.0

    def _predict_single(self, airline: str, origin: str, dest: str, date_str: str, time_str: str) -> float:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        hour, minute = time_str.split(":")
        crs_dep_time = float(f"{int(hour)}{int(minute):02d}")
        distance = self.get_distance(origin, dest)

        input_df = pd.DataFrame({
            "month": [dt.month],
            "day_of_month": [dt.day],
            "day_of_week": [dt.weekday() + 1],
            "op_unique_carrier": [self.le_carrier.transform([airline])[0]],
            "origin": [self.le_origin.transform([origin])[0]],
            "dest": [self.le_dest.transform([dest])[0]],
            "crs_dep_time": [crs_dep_time],
            "distance": [distance],
        })
        scaled = self.scaler.transform(input_df)
        prob = float(self.model.predict_proba(scaled)[0][1])
        return round(prob * 100.0, 1)

    def get_delay_breakdown(self, airline: str, origin: str, dest: str) -> List[Dict]:
        route_key = f"{origin}-{dest}"
        route_reasons = self.stats.get("route_delay_reasons", {}).get(route_key, {})
        airline_reasons = self.stats.get("airline_delay_reasons", {}).get(airline, {})
        overall_reasons = self.stats.get("overall_delay_reasons", {})

        combined = {}
        source_label = "route_and_airline"
        if not route_reasons and not airline_reasons:
            combined = dict(overall_reasons)
            source_label = "network_average"
        else:
            for col in DELAY_LABELS:
                vals = []
                if col in route_reasons:
                    vals.append(route_reasons[col])
                if col in airline_reasons:
                    vals.append(airline_reasons[col])
                combined[col] = round(max(vals), 1) if vals else round(overall_reasons.get(col, 0.0), 1)

        items = [
            {
                "key": col,
                "label": DELAY_LABELS[col],
                "avg_minutes": round(float(val), 1),
                "source": source_label,
            }
            for col, val in combined.items()
        ]
        items.sort(key=lambda x: x["avg_minutes"], reverse=True)
        return items

    def predict(self, airline: str, origin: str, dest: str, date_str: str, time_str: str) -> Dict:
        if not self.model_loaded:
            raise RuntimeError(f"ML model not loaded: {self.load_error}")

        airline = airline.upper().strip()
        origin = origin.upper().strip()
        dest = dest.upper().strip()

        if origin == dest:
            raise ValueError("Origin and destination airports cannot be the same.")
        if airline not in self.le_carrier.classes_:
            raise ValueError(f"Unsupported airline code: {airline}")
        if origin not in self.le_origin.classes_:
            raise ValueError(f"Unsupported origin airport code: {origin}")
        if dest not in self.le_dest.classes_:
            raise ValueError(f"Unsupported destination airport code: {dest}")

        probability = self._predict_single(airline, origin, dest, date_str, time_str)
        distance = self.get_distance(origin, dest)
        est_duration_min = int(round((distance / 490.0) * 60 + 35))

        if probability > 60:
            risk_level = "HIGH RISK"
            risk_code = "high"
        elif probability > 30:
            risk_level = "MODERATE RISK"
            risk_code = "moderate"
        else:
            risk_level = "ON TIME EXPECTED"
            risk_code = "low"

        # Compare departure time slots using the real ML model
        time_comparison = []
        for slot in TIME_SLOTS:
            slot_prob = self._predict_single(airline, origin, dest, date_str, slot)
            time_comparison.append({
                "time": slot,
                "probability": slot_prob,
                "is_selected": slot[:2] == time_str[:2],
            })

        best_slot = min(time_comparison, key=lambda x: x["probability"])

        # Route & airline historical stats
        route_key = f"{origin}-{dest}"
        route_info = self.stats.get("route_stats", {}).get(route_key)
        breakdown = self.get_delay_breakdown(airline, origin, dest)
        historical_reasons = [
            f"{item['label']} ({item['avg_minutes']:.1f} min avg)"
            for item in breakdown[:3]
        ]

        # Compare alternative airlines on this route (top 5 by predicted probability)
        airline_comparison = []
        for code in sorted(list(self.le_carrier.classes_)):
            try:
                p = self._predict_single(code, origin, dest, date_str, time_str)
                airline_comparison.append({
                    "code": code,
                    "name": get_airline_name(code),
                    "probability": p,
                    "is_selected": code == airline,
                })
            except Exception:
                continue
        airline_comparison.sort(key=lambda x: x["probability"])

        return {
            "flight": {
                "airline": airline,
                "airline_name": get_airline_name(airline),
                "origin": get_airport_info(origin),
                "dest": get_airport_info(dest),
                "date": date_str,
                "time": time_str,
                "distance_miles": round(distance, 0),
                "est_duration_min": est_duration_min,
            },
            "probability": probability,
            "confidence": f"{probability:.1f}%",
            "prediction": risk_level,
            "risk_code": risk_code,
            "route_stats": route_info,
            "delay_breakdown": breakdown,
            "historical_reasons": historical_reasons,
            "time_comparison": time_comparison,
            "best_time": best_slot,
            "airline_comparison": airline_comparison[:6],
            "model_type": self.model_type,
        }

    def get_analytics(self) -> Dict:
        airlines = []
        for a in self.stats.get("airlines_summary", []):
            airlines.append({**a, "name": get_airline_name(a["code"])})

        airports = self.stats.get("airports_summary", {})
        eligible = [
            {
                "code": code,
                "city": get_airport_info(code)["city"],
                "name": get_airport_info(code)["name"],
                **st,
            }
            for code, st in airports.items()
            if st.get("flights", 0) >= 500
        ]
        if not eligible:
            eligible = [
                {"code": code, "city": get_airport_info(code)["city"], **st}
                for code, st in airports.items()
            ]
        worst_airports = sorted(eligible, key=lambda x: x["delay_rate"], reverse=True)[:8]
        best_airports = sorted(eligible, key=lambda x: x["delay_rate"])[:8]

        overall_breakdown = [
            {"key": k, "label": DELAY_LABELS.get(k, k), "avg_minutes": v}
            for k, v in self.stats.get("overall_delay_reasons", {}).items()
        ]
        overall_breakdown.sort(key=lambda x: x["avg_minutes"], reverse=True)

        return {
            "summary": self.stats.get("summary", {}),
            "airlines": airlines,
            "hourly": self.stats.get("hourly_stats", []),
            "monthly": self.stats.get("monthly_stats", []),
            "day_of_week": self.stats.get("dow_stats", []),
            "worst_airports": worst_airports,
            "best_airports": best_airports,
            "overall_delay_reasons": overall_breakdown,
        }
