"""Minimal HTTP client the desktop GUI uses to talk to the back-end API."""
#sources used to implent the api_client.py :https://fastapi.tiangolo.com/tutorial/body/
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request
import json

DEFAULT_URL = "http://127.0.0.1:8000"


class ApiClient:
    """Wraps the building, floor, and route endpoints behind plain methods."""

    def __init__(self, base_url: str = DEFAULT_URL, building_id: int = 1) -> None:
        self.base_url = base_url.rstrip("/")
        self.building_id = building_id
        self.building: Optional[Dict[str, Any]] = None

    def _get(self, path: str) -> Any:
        """Send a GET request and return the parsed JSON response."""
        req = urllib.request.Request(f"{self.base_url}{path}")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode())

    def _post(self, path: str, body: Dict[str, Any]) -> Any:
        """Send a POST request with a JSON body and return the parsed response."""
        data = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())

    def get_health(self) -> Optional[Dict[str, Any]]:
        """Return the back-end's health status, or None if unreachable."""
        try:
            return self._get("/api/health")
        except (urllib.error.URLError, TimeoutError, OSError):
            return None

    def load_building(self) -> Dict[str, Any]:
        """Load the configured building, falling back to the first
        available building if the configured id does not exist."""
        try:
            self.building = self._get(f"/api/buildings/{self.building_id}")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            buildings = self._get("/api/buildings")
            if not buildings:
                raise
            self.building_id = int(buildings[0]["id"])
            self.building = self._get(f"/api/buildings/{self.building_id}")
        return self.building

    def get_floor(self, floor_id: str) -> Dict[str, Any]:
        """Return one floor's grid and area data."""
        return self._get(f"/api/buildings/{self.building_id}/floors/{floor_id}")

    def find_route(
        self,
        start: Dict[str, Any],
        end: Dict[str, Any],
        stops: List[Dict[str, Any]],
        avoid_stairs: bool,
    ) -> Dict[str, Any]:
        """Request a route and return its segments and ETA. Raises
        RuntimeError with the server's error message on failure."""
        try:
            return self._post(
                f"/api/buildings/{self.building_id}/route",
                {"start": start, "end": end, "stops": stops, "avoid_stairs": avoid_stairs},
            )
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()
            try:
                detail = json.loads(body).get("detail", body)
            except json.JSONDecodeError:
                detail = body
            raise RuntimeError(str(detail)) from exc
