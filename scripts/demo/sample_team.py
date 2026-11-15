"""Fabricated club, meet schedule and HY3 result files for the static demo.

Everything here is invented and deterministic: no real swimmer, club or meet is used.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

TEAM_CODE = 'DEMO'
SEED = 6321

FIRST_NAMES = {
    'F': ['Avery', 'Maya', 'Elena', 'Nora', 'Priya', 'Sofia', 'Hannah', 'Lucia', 'Imani', 'Clara',
          'Naomi', 'Tessa', 'Mei', 'Ruby', 'Anika', 'Josie', 'Leila', 'Greta', 'Zara', 'Wren',
          'Camila', 'Ivy', 'Talia', 'Esme', 'Noelle', 'Paige', 'Sana', 'Vera', 'Hazel', 'Dalia',
          'Mira', 'Kira'],
    'M': ['Jordan', 'Theo', 'Mateo', 'Owen', 'Arjun', 'Lucas', 'Elias', 'Caleb', 'Darius', 'Felix',
          'Nico', 'Silas', 'Kenji', 'Miles', 'Rohan', 'Jonah', 'Amir', 'Grant', 'Zane', 'Wyatt',
          'Diego', 'Isaac', 'Tobias', 'Emmett', 'Nolan', 'Peter', 'Samir', 'Victor', 'Henry', 'Dominic',
          'Micah', 'Kai'],
}
LAST_NAMES = ['Morgan', 'Brooks', 'Ellis', 'Reed', 'Chen', 'Patel', 'Davis', 'Lee', 'Okafor', 'Nguyen',
              'Alvarez', 'Hughes', 'Kowalski', 'Bennett', 'Tanaka', 'Foster', 'Rahman', 'Castillo',
              'Lindqvist', 'Park', 'Mercer', 'Shah', 'Whitaker', 'Romero', 'Fischer', 'Adeyemi',
              'Sullivan', 'Hoang', 'Marsh', 'Delgado', 'Novak', 'Iyer']

# Median 50 Free (yards) by age; the generated field spreads around these values.
FREE_50 = {
    'F': {8: 42.0, 9: 39.0, 10: 36.2, 11: 33.6, 12: 31.6, 13: 29.6, 14: 28.4, 15: 27.6, 16: 27.1, 17: 26.7, 18: 26.4},
    'M': {8: 42.4, 9: 39.2, 10: 36.3, 11: 33.5, 12: 31.2, 13: 28.6, 14: 26.9, 15: 25.6, 16: 24.7, 17: 24.1, 18: 23.7},
}
# (distance, HY3 stroke letter, stroke family, multiple of the swimmer's 50 Free)
EVENTS = [
    (50, 'A', 'free', 1.0), (100, 'A', 'free', 2.18), (200, 'A', 'free', 4.75), (500, 'A', 'free', 12.8),
    (50, 'B', 'back', 1.17), (100, 'B', 'back', 2.48),
    (50, 'C', 'breast', 1.30), (100, 'C', 'breast', 2.78),
    (50, 'D', 'fly', 1.10), (100, 'D', 'fly', 2.42),
    (100, 'E', 'im', 2.50), (200, 'E', 'im', 5.35),
]
AGE_BANDS = [(0, 8), (9, 10), (11, 12), (13, 14), (15, 99)]


@dataclass(frozen=True)
class Athlete:
    number: int
    first_name: str
    last_name: str
    gender: str
    birth_date: date
    ability: float
    specialty: str

    @property
    def name(self) -> str:
        return f'{self.first_name} {self.last_name}'

    def age_on(self, day: date) -> int:
        return day.year - self.birth_date.year - ((day.month, day.day) < (self.birth_date.month, self.birth_date.day))


@dataclass(frozen=True)
class Meet:
    key: str
    name: str
    venue: str
    start: date
    days: int = 1
    importable: bool = False
    future: bool = False

    @property
    def end(self) -> date:
        return self.start + timedelta(days=self.days - 1)

    @property
    def filename(self) -> str:
        return f'{self.key}-results.hy3'


def roster(today: date, size: int = 64) -> list[Athlete]:
    rng = random.Random(SEED)
    athletes = []
    for index in range(size):
        gender = 'F' if index % 2 == 0 else 'M'
        age = 8 + (index * 7) % 11
        birth = date(today.year - age, today.month, 1) - timedelta(days=rng.randrange(20, 340))
        athletes.append(Athlete(
            number=index + 1,
            first_name=FIRST_NAMES[gender][index // 2],
            last_name=LAST_NAMES[(index * 5 + index // 32) % len(LAST_NAMES)],
            gender=gender, birth_date=birth,
            ability=rng.uniform(0.9, 1.1),
            specialty=rng.choice(['free', 'back', 'breast', 'fly', 'im']),
        ))
    return athletes


def schedule(today: date) -> list[Meet]:
    """Two finished meets wait for their result files; two more are still ahead."""
    def on(offset: int) -> date:
        return today + timedelta(days=offset)
    return [
        Meet('spring-finale', 'Spring Finale', 'Lakeshore Aquatic Center', on(-240), 2),
        Meet('summer-sendoff', 'Summer Send-Off', 'Ridgeview Natatorium', on(-205)),
        Meet('season-opener', 'Season Opener', 'Harbor Community Pool', on(-58)),
        Meet('harvest-sprint', 'Harvest Sprint Meet', 'Ridgeview Natatorium', on(-44)),
        Meet('autumn-classic', 'Autumn Classic', 'Lakeshore Aquatic Center', on(-30), 2),
        Meet('pumpkin-pentathlon', 'Pumpkin Pentathlon', 'Harbor Community Pool', on(-16)),
        Meet('fall-invitational', 'Fall Invitational', 'Northfield University Pool', on(-9), 2, importable=True),
        Meet('rivalry-dual', 'Rivalry Dual Meet', 'Harbor Community Pool', on(-2), importable=True),
        Meet('winter-qualifier', 'Winter Qualifier', 'Lakeshore Aquatic Center', on(12), 2, future=True),
        Meet('holiday-classic', 'Holiday Classic', 'Northfield University Pool', on(33), 3, future=True),
    ]


def _events_for(age: int) -> list[tuple[int, str, str, float]]:
    if age <= 10:
        keep = {(50, 'A'), (100, 'A'), (50, 'B'), (50, 'C'), (50, 'D'), (100, 'E')}
    elif age <= 12:
        keep = {(50, 'A'), (100, 'A'), (200, 'A'), (50, 'B'), (100, 'B'), (50, 'C'), (100, 'C'), (50, 'D'), (100, 'D'), (100, 'E'), (200, 'E')}
    else:
        keep = {(50, 'A'), (100, 'A'), (200, 'A'), (500, 'A'), (100, 'B'), (100, 'C'), (100, 'D'), (200, 'E')}
    return [event for event in EVENTS if (event[0], event[1]) in keep]


def swims(athletes: list[Athlete], meet: Meet, meet_index: int) -> list[tuple[Athlete, int, str, float]]:
    """Return (athlete, distance, stroke letter, seconds) for one meet."""
    rng = random.Random(f'{SEED}:{meet.key}')
    rows = []
    for athlete in athletes:
        if rng.random() < 0.12:
            continue
        age = athlete.age_on(meet.start)
        if age < 7:
            continue
        base = FREE_50[athlete.gender][min(max(age, 8), 18)] * athlete.ability
        available = _events_for(age)
        special = [event for event in available if event[2] == athlete.specialty]
        chosen = {(event[0], event[1]): event for event in rng.sample(available, k=min(len(available), rng.choice([3, 4, 4, 5])))}
        for event in special[:2]:
            chosen[(event[0], event[1])] = event
        for distance, stroke, family, multiple in sorted(chosen.values()):
            form = 1 - 0.003 * meet_index + rng.gauss(0, 0.012)
            if family == athlete.specialty:
                form -= 0.035
            rows.append((athlete, distance, stroke, round(base * multiple * form, 2)))
    return rows


def _record(prefix: str, fields: dict[int, str]) -> str:
    chars = [' '] * 130
    chars[0:2] = prefix
    for start, text in fields.items():
        chars[start:start + len(text)] = text
    return ''.join(chars).rstrip()


def hy3_text(athletes: list[Athlete], meet: Meet, meet_index: int) -> str:
    """Write the HY3 records the importer reads: B1 meet, C1 team, D1 swimmer, E1 entry, E2 result."""
    lines = [
        _record('B1', {2: meet.name[:45], 47: meet.venue[:45],
                       92: meet.start.strftime('%m%d%Y'), 100: meet.end.strftime('%m%d%Y')}),
        _record('C1', {2: TEAM_CODE}),
    ]
    by_athlete: dict[int, list[tuple[int, str, float]]] = {}
    for athlete, distance, stroke, seconds in swims(athletes, meet, meet_index):
        by_athlete.setdefault(athlete.number, []).append((distance, stroke, seconds))
    for athlete in athletes:
        entries = by_athlete.get(athlete.number)
        if not entries:
            continue
        member = f'{athlete.number:05d}'
        age = athlete.age_on(meet.start)
        low, high = next(band for band in AGE_BANDS if band[0] <= age <= band[1])
        lines.append(_record('D1', {
            2: athlete.gender, 3: member, 8: athlete.last_name[:20], 28: athlete.first_name[:20],
            69: f'{age:2d}', 87: athlete.birth_date.strftime('%m%d%Y')}))
        for distance, stroke, seconds in entries:
            lines.append(_record('E1', {2: athlete.gender, 3: member, 15: f'{distance:6d}', 21: stroke,
                                        23: f'{low:2d}', 25: f'{high:3d}'}))
            lines.append(_record('E2', {2: 'F', 3: f'{seconds:8.2f}', 11: 'Y'}))
    return '\n'.join(lines) + '\n'
