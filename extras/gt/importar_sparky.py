# ruff: noqa: E501
"""
Importa en wger-dev (PRUEBAS) los ejercicios y rutinas exportados de SparkyFitness.

Uso (con los JSON exportados en una carpeta):
  docker cp ~/src/wger-migracion/. <contenedor web>:/tmp/sparky/
  docker exec -i -e SPARKY_OWNER='...' -e DRY_RUN=1 <contenedor web> python3 manage.py shell < importar_sparky.py

Variables de entorno: COACH (cuenta que recibe la biblioteca), SPARKY_OWNER (dueño cuyas rutinas entran),
DRY_RUN=0 para guardar (por defecto solo informa).

De los demás dueños solo entran los nombres de los ejercicios; sus presets y planes no.
Health Connect (actividades automáticas) no se importa.
Es re-ejecutable: no duplica ejercicios (busca por nombre) ni rutinas (por nombre y marca en la descripción).
"""

import datetime
import os
import json
import re
from collections import Counter, defaultdict

from django.contrib.auth.models import User
from django.db import transaction

from wger.core.models import Language
from wger.exercises.models import (
    Equipment,
    Exercise,
    ExerciseCategory,
    Muscle,
    Translation,
    UserExercise,
)
from wger.manager.models import (
    Day,
    RepetitionsConfig,
    RestConfig,
    Routine,
    SetsConfig,
    Slot,
    SlotEntry,
    WeightConfig,
)

COACH = os.environ.get('COACH', 'coach')
# Autores (license_author) de importaciones anteriores cuyo grupo muscular se puede corregir
FIX_AUTHORS = {a for a in os.environ.get('FIX_AUTHORS', '').split(',') if a}
LUIS = os.environ[
    'SPARKY_OWNER'
]  # nombre del dueño en el JSON cuyas rutinas y descripciones entran
DRY_RUN = os.environ.get('DRY_RUN', '1') != '0'  # por defecto solo informa
SRC = os.environ.get('SRC', '/tmp/sparky')
MARK = '[importado de SparkyFitness]'

coach = User.objects.get(username=COACH)
es = Language.objects.get(short_name='es')
en = Language.objects.get(short_name='en')
cat = {c.name: c for c in ExerciseCategory.objects.all()}
eq = {e.name: e for e in Equipment.objects.all()}
mus = {m.name_en.lower(): m for m in Muscle.objects.exclude(name_en='')}

MUSCLE = {
    'chest': 'chest',
    'quadriceps': 'quads',
    'middle back': 'lats',
    'lats': 'lats',
    'shoulders': 'shoulders',
    'triceps': 'triceps',
    'biceps': 'biceps',
    'hamstrings': 'hamstrings',
    'abdominals': 'abs',
    'glutes': 'glutes',
    'calves': 'calves',
    'lower back': 'lower back',
}
CAT_BY_MUSCLE = {
    'chest': 'Chest',
    'lats': 'Back',
    'lower back': 'Back',
    'shoulders': 'Shoulders',
    'triceps': 'Arms',
    'biceps': 'Arms',
    'quads': 'Legs',
    'hamstrings': 'Legs',
    'glutes': 'Legs',
    'calves': 'Calves',
    'abs': 'Abs',
    'adductors': 'Legs',
    'abductors': 'Legs',
}
CAT_BY_NAME = [
    (r'gemel|calf|calves|soleo', 'Calves'),
    (
        r'crunch|plank|plancha|abdom|abs\b|oblic|knee raise|elevaci[oó]n de (piernas|rodillas)|rueda',
        'Abs',
    ),
    (
        r'bench|banca|pecho|chest|apertura|fly|pec ?deck|cruce|fondos|dips?\b|push.?up|flexion',
        'Chest',
    ),
    (
        r'remo|row|jal[oó]n|pull|dominad|lat\b|pulldown|espalda|back|pullover|pull over|face pull',
        'Back',
    ),
    (
        r'militar|shoulder|hombro|lateral|deltoid|press arnold|overhead|elevaciones|encogim|shrug',
        'Shoulders',
    ),
    (r'curl|b[ií]ceps|tr[ií]ceps|extensi[oó]n de (codo|tr)|press franc|skull|patada de tr', 'Arms'),
    (
        r'sentadilla|squat|prensa|leg|femoral|cu[aá]driceps|zancada|lunge|hip|gl[uú]te|abduc|aduc|peso muerto|deadlift|step|piern|hack|thrust|puente',
        'Legs',
    ),
    (
        r'cinta|treadmill|bici|bike|cycling|run|walk|eliptic|cardio|rowing machine|remo erg',
        'Cardio',
    ),
]
SPANISH = re.compile(
    r'[áéíóúñ¿¡]|\b(con|de|del|en|sentad|remo|jal[oó]n|polea|m[aá]quina|banca|mancuern|barra|pecho|hombro|piern|gemel|femoral|elevaci|apertura|fondos|zancada|prensa|plancha|inclinad|sentado|tumbado|de pie)\b',
    re.I,
)


def lst(v):
    if not v:
        return []
    if isinstance(v, list):
        return v
    try:
        x = json.loads(v)
        return x if isinstance(x, list) else []
    except Exception:
        return []


def clean(name):
    # '10 🔺Incline Dumbbell Bench Press' -> 'Incline Dumbbell Bench Press'
    n = re.sub(r'[^\w\s\-/()().,+&ºª%\'´áéíóúüñÁÉÍÓÚÜÑ]', ' ', name or '')
    n = re.sub(r'^\s*\d+[\s.\-)]*', '', n)
    return re.sub(r'\s+', ' ', n).strip()


NAME_MAX = (
    200  # largo del nombre en wger; el mismo corte para crear y para buscar, así no se duplica
)


def norm(name):
    return clean(name)[:NAME_MAX].lower()


def category_for(x, muscles):
    c = (x.get('category') or '').strip().lower()
    if c in ('cardio', 'abs', 'back', 'chest', 'legs', 'arms', 'shoulders', 'calves'):
        return cat[c.capitalize()], 'categoría'
    for m in muscles:
        if m in CAT_BY_MUSCLE:
            return cat[CAT_BY_MUSCLE[m]], 'músculo'
    for pattern, name in CAT_BY_NAME:
        if re.search(pattern, x['name'], re.I):
            return cat[name], 'nombre'
    return cat['Arms'], 'SIN PISTAS'


by_name = {}
for t in Translation.objects.select_related('exercise').all():
    by_name.setdefault(norm(t.name), t.exercise)

exercises = json.load(open(f'{SRC}/ejercicios-sparky.json', encoding='utf-8'))
report = Counter()
guessed = []
fixed = []
mapping = {}  # SparkyFitness exercise id -> wger Exercise


@transaction.atomic
def run():
    for x in exercises:
        if (x.get('source') or '') == 'Health Connect':
            report['omitido Health Connect'] += 1
            continue
        key = norm(x['name'])
        prim = [MUSCLE.get(m.lower(), m.lower()) for m in lst(x.get('primary_muscles'))]
        sec = [MUSCLE.get(m.lower(), m.lower()) for m in lst(x.get('secondary_muscles'))]
        equipment = [
            {'bodyweight': 'none (bodyweight exercise)', 'pull-up bar': 'Pull-up bar'}.get(
                e.lower()
            )
            for e in lst(x.get('equipment'))
        ]
        if key in by_name:
            ex = by_name[key]
            report['ya existía (enlazado)'] += 1
            # Solo rellena lo que falta: nunca cambia músculos o material ya puestos
            if not ex.muscles.exists() and any(m in mus for m in prim):
                ex.muscles.set([mus[m] for m in dict.fromkeys(prim) if m in mus])
                ex.muscles_secondary.set(
                    [mus[m] for m in dict.fromkeys(sec) if m in mus and m not in prim]
                )
                report['músculos completados'] += 1
            # Ejercicios de una importación anterior nuestra (FIX_AUTHORS): corrige el grupo
            # con lo que dice SparkyFitness (categoría, músculos o, si no, el nombre)
            if ex.license_author in FIX_AUTHORS:
                category, why = category_for(x, prim)
                if why != 'SIN PISTAS' and ex.category_id != category.id:
                    fixed.append((clean(x['name']), ex.category.name, category.name))
                    ex.category = category
                    ex.save(update_fields=['category'])
                    report['grupo corregido'] += 1
            if not ex.equipment.exists() and any(e in eq for e in equipment):
                ex.equipment.set([eq[e] for e in equipment if e in eq])
                report['material completado'] += 1
        else:
            category, why = category_for(x, prim)
            if why in ('nombre', 'SIN PISTAS'):
                guessed.append((x['name'], category.name, why))
            ex = Exercise.objects.create(
                category=category, license_id=2, license_author=coach.username
            )
            ex.muscles.set([mus[m] for m in dict.fromkeys(prim) if m in mus])
            ex.muscles_secondary.set(
                [mus[m] for m in dict.fromkeys(sec) if m in mus and m not in prim]
            )
            ex.equipment.set([eq[e] for e in equipment if e in eq])
            # De otros dueños solo el nombre
            text = (
                (x.get('description') or ' '.join(lst(x.get('instructions'))))
                if x.get('owner') == LUIS
                else ''
            )
            machine = (
                x.get('mechanic')
                if x.get('mechanic')
                and not re.fullmatch(r'(isolation|compound)', x['mechanic'], re.I)
                else None
            )
            if machine and x.get('owner') == LUIS:
                text = (text + '\n' if text else '') + f'Máquina: {machine}'
            Translation.objects.create(
                exercise=ex,
                name=clean(x['name'])[:NAME_MAX],
                description=text or '',
                language=es if SPANISH.search(x['name']) else en,
                license_id=2,
                license_author=coach.username,
            )
            by_name[key] = ex
            report['creado'] += 1
        mapping[x['id']] = ex
        _, made = UserExercise.objects.get_or_create(
            user=coach, exercise=ex, defaults={'origin': 'imported'}
        )
        report['añadido a la biblioteca del coach' if made else 'ya estaba en la biblioteca'] += 1

    # ---- Rutinas: solo las de SPARKY_OWNER ----
    presets = [
        p
        for p in json.load(open(f'{SRC}/presets-sparky.json', encoding='utf-8'))
        if p['owner'] == LUIS
    ]
    plans = [
        p
        for p in json.load(open(f'{SRC}/planes-sparky.json', encoding='utf-8'))
        if p['owner'] == LUIS
    ]

    def fill_day(day, preset, slot_order=1):
        groups = defaultdict(list)
        order = []
        for pe in sorted(preset['exercises'], key=lambda e: e['sort_order']):
            k = pe['superset_group'] or f'solo-{pe["id"]}'
            if k not in groups:
                order.append(k)
            groups[k].append(pe)
        for k in order:
            members = groups[k]
            if (
                len(members) > 1
            ):  # superserie: un slot con varios ejercicios, valores de su serie principal
                slot = Slot.objects.create(day=day, order=slot_order)
                slot_order += 1
                for i, pe in enumerate(members, 1):
                    if not pe.get('sets'):
                        report['ejercicio sin series (omitido)'] += 1
                        continue
                    work = [s for s in pe['sets'] if s.get('set_type') != 'Warm-up'] or pe['sets']
                    add_entry(slot, i, pe, work[0], len(work), None)
                continue
            pe = members[0]
            runs = []
            for s in sorted(pe['sets'], key=lambda s: s.get('set_number') or 0):
                sig = (
                    s.get('set_type') == 'Warm-up',
                    s.get('reps'),
                    s.get('weight'),
                    s.get('duration'),
                    s.get('rest_time'),
                )
                if runs and runs[-1][0] == sig:
                    runs[-1][1].append(s)
                else:
                    runs.append((sig, [s]))
            for sig, sets in runs:
                slot = Slot.objects.create(day=day, order=slot_order)
                slot_order += 1
                add_entry(
                    slot,
                    1,
                    pe,
                    sets[0],
                    len(sets),
                    'Calentamiento'
                    if sig[0]
                    else (
                        sets[0].get('set_type')
                        if sets[0].get('set_type') not in ('Working Set', 'normal')
                        else None
                    ),
                )
        return slot_order

    def add_entry(slot, order, pe, s, n, comment):
        ex = mapping.get(pe['exercise_id'])
        if ex is None:
            report['ejercicio de preset sin pareja (omitido)'] += 1
            return
        timed = not s.get('reps') and s.get('duration')
        notes = ' · '.join(filter(None, [comment, s.get('notes')]))
        e = SlotEntry.objects.create(
            slot=slot,
            exercise=ex,
            order=order,
            comment=notes[:100],
            repetition_unit_id=3 if timed else 1,
            weight_unit_id=1,
        )
        SetsConfig.objects.create(slot_entry=e, iteration=1, value=n)
        reps = s.get('duration') if timed else s.get('reps')
        if reps:
            RepetitionsConfig.objects.create(slot_entry=e, iteration=1, value=reps)
        if s.get('weight'):
            WeightConfig.objects.create(slot_entry=e, iteration=1, value=s.get('weight'))
        if s.get('rest_time'):
            RestConfig.objects.create(slot_entry=e, iteration=1, value=s.get('rest_time'))
        report['series importadas'] += n

    taken = Counter()  # dos presets con el mismo nombre: el segundo lleva « 2»

    def routine(name, start, end, template=False):
        name = name.strip()[:25]
        taken[name] += 1
        if taken[name] > 1:
            name = f'{name[:22]} {taken[name]}'
        old = Routine.objects.filter(user=coach, name=name, description__contains=MARK).first()
        if old:
            report['rutina ya importada (omitida)'] += 1
            if template and not old.is_template:
                # Plantillas: no cuentan como rutina en curso del entrenador
                old.is_template = True
                old.save(update_fields=['is_template'])
                report['rutina pasada a plantilla'] += 1
            return None
        report['rutinas creadas'] += 1
        return Routine.objects.create(
            user=coach,
            name=name,
            description=MARK,
            start=start,
            end=end,
            fit_in_week=True,
            is_template=template,
        )

    today = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    by_id = {p['id']: p for p in presets}
    in_plans = set()
    for plan in plans:
        title = plan.get('plan_name') or plan.get('name') or 'Plan'
        start = (
            datetime.date.fromisoformat(plan['start_date'][:10])
            if plan.get('start_date')
            else monday
        )
        # wger pone el día 1 de la rutina en su fecha de inicio: empezamos en lunes
        start += datetime.timedelta(days=(7 - start.weekday()) % 7)
        end = (
            datetime.date.fromisoformat(plan['end_date'][:10])
            if plan.get('end_date')
            else start + datetime.timedelta(weeks=12)
        )
        rows = plan.get('assignments') or []
        if not rows:
            print('AVISO: el plan no tiene días', title, list(plan.keys()))
        by_dow = defaultdict(list)
        for a in rows:
            if a.get('day_of_week') is None:
                report['fila de plan sin día de la semana (omitida)'] += 1
                continue
            # SparkyFitness: 0 = domingo (getDay de JavaScript); wger: orden 1 = lunes
            by_dow[(int(a['day_of_week']) + 6) % 7].append(a)
        r = routine(title, start, end)
        if not r:
            continue
        for dow in range(7):
            items = sorted(
                by_dow.get(dow, []),
                key=lambda a: (a.get('session_index') or 0, a.get('sort_order') or 0),
            )
            parts = []  # presets enteros y ejercicios sueltos, en orden
            for a in items:
                pid = a.get('workout_preset_id') or a.get('preset_id')
                if pid:
                    if pid in by_id and by_id[pid] not in parts:
                        parts.append(by_id[pid])
                elif a.get('exercise_id'):
                    parts.append(
                        {
                            'name': a.get('session_name') or a.get('exercise_name') or 'Sesión',
                            'exercises': [
                                {
                                    'id': f'a{a.get("id", id(a))}',
                                    'sort_order': a.get('sort_order') or 0,
                                    'superset_group': None,
                                    'exercise_id': a['exercise_id'],
                                    'sets': a.get('sets') or [],
                                }
                            ],
                        }
                    )
            name = ' + '.join(dict.fromkeys(x['name'].strip() for x in parts)) or 'Descanso'
            d = Day.objects.create(routine=r, order=dow + 1, name=name[:20], is_rest=not parts)
            slot_order = 1
            for x in parts:
                if x.get('id'):
                    in_plans.add(x['id'])
                slot_order = fill_day(d, x, slot_order)
    taken.clear()  # los nombres del plan y de las plantillas no compiten
    for p in presets:  # cada preset también como plantilla de un día, para asignarlo suelto
        r = routine(p['name'], monday, monday + datetime.timedelta(weeks=8), template=True)
        if r:
            d = Day.objects.create(routine=r, order=1, name=p['name'].strip()[:20], is_rest=False)
            fill_day(d, p)

    print(dict(report))
    print('Grupo corregido:', len(fixed))
    for f in fixed:
        print('   ', f)
    print('Categoría deducida por nombre o sin pistas:', len(guessed))
    for g in guessed:
        print('  ', g)
    if DRY_RUN:
        raise RuntimeError('DRY_RUN: no se ha guardado nada')


try:
    run()
except RuntimeError as e:
    print(e)
