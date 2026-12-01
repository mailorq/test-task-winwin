import json
import os
import re
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

from model import ask_model
from prompts import FILTERS

MAX_MESSAGE = 2000
DEMO_OFFERS = 38
ANY = "any"
INTRO = "I'm the hotel search assistant of WinWin.travel. "
REFUSAL = "I can only help you set up a hotel search. "

HAARLEM = (
    "Hey! Going to Haarlem 15-18 Aug. I am traveling solo and looking for a quiet, cozy hotel - ideally "
    "something family-run or boutique, not a big chain. The room should be at least 30 square meters, with "
    "strong in-room Wi-Fi, a real double bed (not two twins pushed together), and good soundproofing - I hate "
    "hearing hallway noise or the bar downstairs. I’d love a rain shower, some floor space to stretch or do "
    "yoga, and a reading light on both sides of the bed. Bonus points if there’s a coworking-style lounge or "
    "reading room with natural light. Staff speaking English or Dutch would be great!")
MAY = "I need something in May"
WORLDWIDE = "Suggest best deals worldwide"


def _filter(name, strength="prefer", include=True, minimum=None, maximum=None):
    return {"id": name, "include": include, "strength": strength, "min": minimum, "max": maximum}


def _answer(destination=None, check_in=None, check_out=None, adults=None, children=None,
            filters=(), unmapped=(), off_topic=False, about_assistant=False):
    return {"destination": destination, "check_in": check_in, "check_out": check_out,
            "adults": adults, "children": children, "filters": list(filters),
            "unmapped": list(unmapped), "off_topic": off_topic, "about_assistant": about_assistant}


# expected model output for the three messages
TEMPLATES = {
    HAARLEM: _answer(
        destination="Haarlem",
        check_in={"day": 15, "month": 8, "year": None},
        check_out={"day": 18, "month": 8, "year": None},
        adults=1, children=0,
        filters=[
            _filter("quiet"),
            _filter("boutique"),
            _filter("room_size_m2", "must", minimum=30),
            _filter("strong_wifi", "must"),
            _filter("double_bed", "must"),
            _filter("soundproofing", "must"),
            _filter("rain_shower"),
        ],
        unmapped=[
            "cozy", "family-run", "not a big chain", "floor space to stretch or do yoga",
            "a reading light on both sides of the bed",
            "coworking-style lounge or reading room with natural light",
            "Staff speaking English or Dutch",
        ]),
    MAY: _answer(check_in={"day": None, "month": 5, "year": None}),
    WORLDWIDE: _answer(),
}


def template_model(message, today):
    return TEMPLATES[message]


def to_date(parts, today):
    if not parts or not parts["day"] or not parts["month"]:
        return None
    try:
        found = date(parts["year"] or today.year, parts["month"], parts["day"])
        if not parts["year"] and found < today:
            found = found.replace(year=today.year + 1)
    except ValueError:
        return None
    return found if found >= today else None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def build_filters(found, message):
    """Every filter is present; the ones the traveler did not mention are "any"."""
    stated = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", message)}
    result = dict.fromkeys(FILTERS, ANY)
    for item in found:
        name = item["id"]
        if name not in FILTERS:
            continue
        strength = "must" if item["strength"] == "must" else "prefer"
        if FILTERS[name] == "bool":
            result[name] = strength if item["include"] is True else "exclude"
            continue
        # a limit the traveler never wrote is dropped
        low, high = (n if type(n) in (int, float) and n in stated else None
                     for n in (item["min"], item["max"]))
        if low is not None or high is not None:
            result[name] = {"min": low, "max": high, "strength": strength}
    return result


def count_offers(search):
    # stands in for the hotel database
    return DEMO_OFFERS


def _question(search):
    filters = search["filters"]
    wanted = ("must", "prefer")
    if filters["pet_friendly"] in wanted and filters["no_pets"] in wanted:
        filters["pet_friendly"] = filters["no_pets"] = ANY
        return "Pet friendly and no pets contradict each other. Which one should I keep?"
    missing = [name for name, value in (
        ("the city", search["destination"]),
        ("the exact dates", search["check_in"] and search["check_out"]),
        ("the number of guests", search["adults"])) if not value]
    if not missing:
        return None
    listed = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
    return f"Please tell me {listed}."


def handle(message, model=template_model, today=None):
    today = today or date.today()
    message = "".join(c for c in message if c.isprintable() or c in "\n\t").strip()
    if not message or len(message) > MAX_MESSAGE:
        raise ValueError("message is empty or too long")
    answer = model(message, today)

    # model output is untrusted: no string from it reaches the reply unless the traveler wrote it
    destination = answer["destination"]
    if destination and destination.lower() not in message.lower():
        destination = None
    check_in = to_date(answer["check_in"], today)
    check_out = to_date(answer["check_out"], today)
    if check_in and check_out and check_out <= check_in:
        check_out = None
    search = {
        "destination": destination,
        "check_in": check_in and check_in.isoformat(),
        "check_out": check_out and check_out.isoformat(),
        "adults": _count(answer["adults"]),
        "children": _count(answer["children"]),
        "filters": build_filters(answer["filters"], message),
        "unmapped": [text for text in answer["unmapped"] if text in message],
        "offer_count": None,
    }

    reply = INTRO if answer["about_assistant"] is True else ""
    reply += REFUSAL if answer["off_topic"] is True else ""
    question = _question(search)
    if question:
        reply += question
    else:
        search["offer_count"] = count_offers(search)
        reply += (f"There are {search['offer_count']} hotels available in {search['destination']} "
                  f"from {search['check_in']} to {search['check_out']} that match your filters.")
    search["reply"] = reply
    return search


def make_server(model, port=8000):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", 0))
                # another web page cannot send application/json here without a CORS preflight
                if self.path != "/search" or self.headers.get_content_type() != "application/json":
                    return self._send(404, {"error": "use POST /search with JSON"})
                if not 0 < length <= 10_000:
                    return self._send(413, {"error": "bad request size"})
                message = json.loads(self.rfile.read(length))["message"]
                self._send(200, handle(message, model))
            except KeyError:
                self._send(404, {"error": "no template for this message, or a field is missing"})
            except (ValueError, TypeError, AttributeError):
                self._send(400, {"error": "invalid request"})
            except OSError:
                self._send(502, {"error": "the service is unavailable"})

        def _send(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    if "--live" in args and not os.environ.get("LLM_API_KEY"):
        sys.exit("LLM_API_KEY is not set")
    model = ask_model if "--live" in args else template_model
    if "serve" in args:
        print("POST http://127.0.0.1:8000/search")
        make_server(model).serve_forever()
    for message in TEMPLATES:
        print(f"> {message}")
        print(json.dumps(handle(message, model), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
