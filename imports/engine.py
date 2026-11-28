"""Import en lot : UN fichier CSV peut créer des examens (questions), des cours, des TD et des corrigés,
dans plusieurs matières / pays / niveaux. Tout arrive en BROUILLON.

Deux temps : `build_plan` lit et vérifie TOUT sans rien écrire (et décrit ce qui sera créé),
puis `apply_plan` écrit en une seule transaction (tout ou rien).

Colonnes (première ligne ; virgule ou point-virgule ; UTF-8 ou Excel) :
  type            question | cours | resume | td | corrige             (obligatoire)
  matiere, pays, filiere, niveau   facultatifs : une cellule vide prend la valeur par défaut du formulaire.
                          « niveau » = l'année (ex. 3e année) ; « filiere » (ex. Médecine) la place au bon endroit, et
                          est obligatoire seulement si le même nom d'année existe dans plusieurs filières.
  Pour type = question :  examen (titre de l'examen), question, a..h, correct, points, explication, notation,
                          duree (minutes), seuil (% de réussite)
  Pour type = cours/td/corrige :  titre, description, texte, prix (DC), fichier (nom d'un PDF/photo du ZIP joint)
                          corrige : td = titre du TD concerné
  Colonne facultative « cours » (sur une ligne td ou question) : titre du cours à lier. Le cours est cherché dans
  le fichier, sinon parmi tes cours déjà créés, sinon une fiche « à compléter » est créée (tu y ajouteras le PDF ensuite) ; l'élève ouvre alors le cours en un clic depuis le TD / l'examen.
"""
import csv
import io
import re
import unicodedata
import zipfile

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils.text import slugify

from catalog.models import Country, GradeLevel, Subject, Track
from content.models import MAX_PRICE_DC, Content
from content.validators import validate_upload
from core.images import is_image_name, optimize_image
from exams import csv_import as exam_rows
from exams.models import Chapter, Choice, Exam, Question

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_FILES = 20
MAX_ROWS = 1000
MAX_BODY = 50_000
MAX_ZIP_MEMBERS = 300
MAX_ZIP_TOTAL = 300 * 1024 * 1024

TYPE_WORDS = {'resume': 'summary', 'résumé': 'summary', 'summary': 'summary', 'question': 'question', 'cours': 'course', 'course': 'course', 'td': 'td',
              'corrige': 'correction', 'corrigé': 'correction', 'correction': 'correction'}
ALIASES = {'matière': 'matiere', 'subject': 'matiere', 'country': 'pays', 'niveau': 'niveau', 'level': 'niveau',
           'titre': 'titre', 'title': 'titre', 'texte': 'texte', 'text': 'texte', 'contenu': 'texte',
           'prix': 'prix', 'price': 'prix', 'fichier': 'fichier', 'file': 'fichier',
           'durée': 'duree', 'duree': 'duree', 'seuil': 'seuil', 'examen': 'examen', 'exam': 'examen',
           'description': 'description', 'td': 'td', 'type': 'type',
           'filière': 'filiere', 'filiere': 'filiere', 'track': 'filiere', 'faculté': 'filiere', 'faculte': 'filiere', 'classe': 'niveau',
           'cours': 'cours', 'cours lié': 'cours', 'cours_lie': 'cours', 'cours lie': 'cours', 'leçon': 'cours', 'lecon': 'cours'}


class ImportErrors(Exception):
    def __init__(self, errors):
        super().__init__('; '.join(errors[:3]))
        self.errors = errors


def norm_name(value):
    """Comparaison tolérante : sans accents, sans majuscules, espaces simplifiés."""
    s = unicodedata.normalize('NFKD', value or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', s).strip().casefold()


def clean_name(value):
    return re.sub(r'\s+', ' ', value or '').strip()


def lineref(n):
    """Libellé d'une ligne : « ligne 3 » (un seul CSV) ou « ventes.csv, ligne 3 » (plusieurs CSV)."""
    return f'ligne {n}' if isinstance(n, int) else n


def L(n):
    r = lineref(n)
    return r[0].upper() + r[1:] if r.startswith('ligne ') else r


def pack_csvs(files):
    """Plusieurs CSV -> un seul bloc d'octets (ZIP) pour les garder entre l'aperçu et la confirmation."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, (name, data) in enumerate(files):
            z.writestr(f'{i:02d}-{name}', data)
    return buf.getvalue()


def unpack_csvs(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return [(info.filename[3:], z.read(info)) for info in sorted(z.infolist(), key=lambda i: i.filename)]


def read_rows_many(files):
    """Lit plusieurs CSV et les fusionne ; chaque ligne garde le nom de son fichier pour les messages d'erreur."""
    if len(files) > MAX_CSV_FILES:
        return [], [f'Trop de fichiers CSV (maximum {MAX_CSV_FILES} à la fois).']
    if len(files) == 1:
        return read_rows(files[0][1])
    rows, errors = [], []
    for name, data in files:
        r, e = read_rows(data)
        errors += [f'{name} : {x}' for x in e]
        rows += [(f'{name}, ligne {n}', row) for n, row in r]
    return rows, errors


def _header(h):
    base = exam_rows._norm(h)
    return ALIASES.get(base, base)


def read_rows(csv_bytes):
    """Lit le CSV. Retourne (liste de (n° de ligne, dict), erreurs)."""
    if len(csv_bytes) > MAX_CSV_BYTES:
        return [], ['Fichier CSV trop lourd (5 Mo maximum).']
    try:
        text = csv_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            text = csv_bytes.decode('cp1252')
        except UnicodeDecodeError:
            return [], ['Impossible de lire le fichier : enregistre-le en UTF-8.']
    if '\x00' in text:
        return [], ["Ce fichier n'est pas un CSV texte (Excel .xlsx ? Enregistre-le en « CSV UTF-8 »)."]
    sample = text[:4096]
    reader = csv.reader(io.StringIO(text), delimiter=';' if sample.count(';') > sample.count(',') else ',')
    try:
        header = [_header(h) for h in next(reader)]
    except StopIteration:
        return [], ['Le fichier est vide.']
    if 'type' not in header:
        return [], ["Il manque la colonne « type » (question, cours, resume, td ou corrige) sur la première ligne."]
    rows = []
    for n, cells in enumerate(reader, start=2):
        if not any((c or '').strip() for c in cells):
            continue
        if len(rows) >= MAX_ROWS:
            return rows, [f'Trop de lignes (maximum {MAX_ROWS} par fichier).']
        rows.append((n, {h: (cells[i].strip() if i < len(cells) else '') for i, h in enumerate(header)}))
    if not rows:
        return [], ['Aucune ligne trouvée.']
    return rows, []


AMBIGUOUS = ('ambiguous', None)


class Catalog:
    """Résout les noms de matière / pays / filière / année (tolérant) et retient ce qui n'existe pas encore."""

    def __init__(self):
        self.subjects = {norm_name(s.name): s for s in Subject.objects.all()}
        self.tracks = {norm_name(t.name): t for t in Track.objects.all()}
        self.grades = {}  # (clé de filière ou None, nom normalisé) -> année
        for g in GradeLevel.objects.select_related('track'):
            self.grades[(norm_name(g.track.name) if g.track_id else None, norm_name(g.name))] = g
        self.countries = {norm_name(c.name): c for c in Country.objects.all()}
        self.new_subjects, self.new_tracks, self.new_grades = {}, {}, {}  # clé -> nom (ou (filière, nom))

    def subject(self, name):
        key = norm_name(name)
        if key in self.subjects:
            return self.subjects[key]
        self.new_subjects.setdefault(key, clean_name(name)[:100])
        return ('new', key)  # sera créé à la confirmation

    def track(self, name):
        key = norm_name(name)
        if key in self.tracks:
            return self.tracks[key]
        self.new_tracks.setdefault(key, clean_name(name)[:100])
        return ('new', key)

    def grade(self, name, track_name=''):
        """Année : avec « filiere » on la cherche dans cette filière ; sans, le nom doit être non ambigu."""
        gkey = norm_name(name)
        if track_name:
            tkey = norm_name(track_name)
            self.track(track_name)  # enregistre la filière si elle est nouvelle
            if (tkey, gkey) in self.grades:
                return self.grades[(tkey, gkey)]
            self.new_grades.setdefault((tkey, gkey), (clean_name(track_name)[:100], clean_name(name)[:100]))
            return ('new', (tkey, gkey))
        found = [g for (tk, gk), g in self.grades.items() if gk == gkey]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            return AMBIGUOUS
        self.new_grades.setdefault((None, gkey), (None, clean_name(name)[:100]))
        return ('new', (None, gkey))

    def country(self, name):
        return self.countries.get(norm_name(name))


def read_zip(zip_bytes, errors):
    """Index {nom de fichier en minuscules: ZipInfo}. On ne décompresse jamais sur le disque."""
    if not zip_bytes:
        return None, {}
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        errors.append("Le fichier ZIP est illisible.")
        return None, {}
    infos = [i for i in zf.infolist() if not i.is_dir() and not i.filename.startswith('__MACOSX')]
    if len(infos) > MAX_ZIP_MEMBERS:
        errors.append(f'ZIP trop volumineux : {MAX_ZIP_MEMBERS} fichiers maximum.')
        return None, {}
    if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
        errors.append('ZIP trop volumineux une fois décompressé.')
        return None, {}
    index = {}
    for i in infos:
        key = i.filename.replace('\\', '/').rsplit('/', 1)[-1].casefold()
        if key in index:
            errors.append(f'ZIP : deux fichiers portent le même nom « {key} ».')
        index[key] = i
    return zf, index


def build_plan(user, csv_bytes, zip_bytes=b'', defaults=None, allow_duplicates=False):
    """Lit et vérifie tout. Retourne le plan ; lève ImportErrors s'il y a la moindre erreur."""
    defaults = defaults or {}
    rows, errors = read_rows_many(csv_bytes) if isinstance(csv_bytes, (list, tuple)) else read_rows(csv_bytes)
    if errors and not rows:
        raise ImportErrors(errors)
    cat = Catalog()
    zf, zindex = read_zip(zip_bytes, errors)
    exams, contents = {}, []

    def err(n, msg):
        errors.append(f'{L(n)} : {msg}')

    def where(n, row, need_subject=True):
        """matière / pays / niveau d'une ligne : la cellule, sinon la valeur par défaut du formulaire."""
        out = {}
        s = row.get('matiere') or defaults.get('matiere', '')
        out['subject'] = cat.subject(s) if s else None
        c = row.get('pays') or defaults.get('pays', '')
        out['country'] = cat.country(c) if c else None
        if c and out['country'] is None:
            err(n, f"pays « {c} » inconnu : ajoute-le d'abord dans Matières, pays et niveaux.")
        g = row.get('niveau') or defaults.get('niveau', '')
        out['grade'] = cat.grade(g, row.get('filiere') or defaults.get('filiere', '')) if g else None
        if out['grade'] is AMBIGUOUS:
            err(n, f"l'année « {g} » existe dans plusieurs filières : ajoute la colonne « filiere » (ex. Médecine).")
            out['grade'] = None
        if out['subject'] is None and need_subject:
            err(n, "aucune matière : remplis la colonne « matiere » ou choisis une matière par défaut.")
        return out

    for n, row in rows:
        kind = TYPE_WORDS.get(row.get('type', '').strip().lower())
        if kind is None:
            err(n, "« type » doit être question, cours, resume, td ou corrige.")
            continue
        if kind == 'question':
            if not user.can_create_exams:
                err(n, "tu n'as pas le droit de créer des examens.")
                continue
            title = clean_name(row.get('examen', ''))
            if not title:
                err(n, 'la colonne « examen » (titre de l\'examen) est vide.')
                continue
            q = exam_rows._check(row)
            if isinstance(q, str):
                err(n, q)
                continue
            key = norm_name(title)
            ex = exams.get(key)
            loc = where(n, row, need_subject=ex is None)
            if ex is None:
                duration, passing = row.get('duree', '') or '0', row.get('seuil', '') or '60'
                if not duration.isdigit() or int(duration) > 600:
                    err(n, 'la durée doit être un nombre de minutes entre 0 et 600.')
                    continue
                if not passing.isdigit() or int(passing) > 100:
                    err(n, 'le seuil doit être un pourcentage entre 0 et 100.')
                    continue
                ex = exams[key] = {'title': title[:200], 'line': n, 'questions': [], 'duration': int(duration),
                                   'passing': int(passing), 'course_ref': clean_name(row.get('cours', '')), **loc}
            else:
                for field in ('subject', 'grade', 'country'):
                    if loc[field] is not None and loc[field] != ex[field]:
                        err(n, f"l'examen « {title} » apparaît avec une {'matière' if field == 'subject' else 'classe/pays'} différente de sa première ligne ({lineref(ex['line'])}).")
                        break
            ref = clean_name(row.get('cours', ''))
            if ref and not ex['course_ref']:
                ex['course_ref'] = ref
            elif ref and norm_name(ref) != norm_name(ex['course_ref']):
                err(n, f"l'examen « {title} » indique deux cours liés différents.")
            ex['questions'].append(q)
        else:
            if not user.can_create_courses:
                err(n, "tu n'as pas le droit de créer des cours ou des TD.")
                continue
            title = clean_name(row.get('titre', ''))
            if not title:
                err(n, 'la colonne « titre » est vide.')
                continue
            loc = where(n, row)
            body = row.get('texte', '')
            if len(body) > MAX_BODY:
                err(n, f'le texte dépasse {MAX_BODY} caractères : coupe-le en plusieurs cours.')
                continue
            price = row.get('prix', '') or '0'
            if not price.isdigit() or int(price) > MAX_PRICE_DC:
                err(n, f'le prix doit être un entier de 0 à {MAX_PRICE_DC} DC.')
                continue
            file_info = None
            fname = clean_name(row.get('fichier', ''))
            if fname and zindex:
                info = zindex.get(fname.replace('\\', '/').rsplit('/', 1)[-1].casefold())
                if info is not None:  # absent du ZIP : pas une erreur, le PDF sera ajouté plus tard
                    if info.file_size > settings.MAX_UPLOAD_MB * 1024 * 1024:
                        err(n, f"fichier « {fname} » trop lourd (maximum {settings.MAX_UPLOAD_MB} Mo).")
                        continue
                    file_info = info
            item = {'kind': kind, 'title': title[:200], 'line': n, 'description': row.get('description', '')[:5000],
                    'body': body, 'price': int(price), 'file': file_info, 'file_name': fname, 'expected': bool(fname and not file_info),
                    'chapter': row.get('chapter', '')[:100] if kind in ('course', 'td', 'summary') else '',
                    'td_ref': clean_name(row.get('td', '')), 'course_ref': clean_name(row.get('cours', '')) if kind in ('td', 'summary') else '', **loc}
            if kind == 'summary' and not item['course_ref']:
                err(n, "un résumé doit indiquer le titre de son cours dans la colonne « cours ».")
                continue
            if kind == 'correction' and not item['td_ref']:
                err(n, "un corrigé doit indiquer le titre de son TD dans la colonne « td ».")
                continue
            contents.append(item)

    # corrigés : le TD doit exister dans le fichier ou déjà chez l'auteur
    td_in_file = {norm_name(c['title']): c for c in contents if c['kind'] == 'td'}
    for c in contents:
        if c['kind'] != 'correction':
            continue
        ref = norm_name(c['td_ref'])
        if ref in td_in_file:
            c['td_obj'] = None
            c['td_in_file'] = ref
        else:
            matches = [t for t in Content.objects.filter(kind='td', author=user) if norm_name(t.title) == ref]
            if len(matches) == 1:
                c['td_obj'] = matches[0]
            else:
                errors.append(f"{L(c['line'])} : TD « {c['td_ref']} » " + ('introuvable (ni dans le fichier, ni dans tes TD).' if not matches else 'ambigu (plusieurs de tes TD portent ce titre).'))

    # cours liés (TD et examens) : le cours doit exister dans le fichier ou déjà chez l'auteur
    course_in_file = {norm_name(c['title']): c for c in contents if c['kind'] == 'course'}
    own_courses = None
    for obj in [*exams.values(), *(c for c in contents if c['kind'] in ('td', 'summary'))]:
        ref = obj.get('course_ref')
        obj['course_obj'], obj['course_in_file'] = None, None
        if not ref:
            continue
        key = norm_name(ref)
        if key in course_in_file:
            obj['course_in_file'] = key
            continue
        if own_courses is None:
            own_courses = list(Content.objects.filter(kind='course', author=user).exclude(status='archived'))
        matches = [c for c in own_courses if norm_name(c.title) == key]
        if len(matches) == 1:
            obj['course_obj'] = matches[0]
        elif not matches:
            # cours pas encore créé : on prépare une fiche « à compléter » (brouillon) ; tu y ajouteras le PDF ensuite
            ph = {'kind': 'course', 'title': ref[:200], 'line': obj['line'], 'description': '', 'body': '', 'price': 0,
                  'file': None, 'file_name': '', 'td_ref': '', 'course_ref': '', 'placeholder': True,
                  'subject': obj['subject'], 'country': obj['country'], 'grade': obj['grade']}
            contents.append(ph)
            course_in_file[key] = ph
            obj['course_in_file'] = key
        else:
            errors.append(f"{L(obj['line'])} : cours « {ref} » ambigu (plusieurs de tes cours portent ce titre).")

    # nouveaux éléments du catalogue : réservés à ceux qui gèrent le catalogue
    if (cat.new_subjects or cat.new_grades or cat.new_tracks) and not user.can_manage_catalog:
        errors.append("Ce fichier utilise des matières, filières ou années qui n'existent pas, et tu n'as pas le droit d'en créer.")

    # doublons (même auteur, même titre) : refusés sauf autorisation explicite
    if not allow_duplicates:
        for ex in exams.values():
            if Exam.objects.filter(author=user, title__iexact=ex['title']).exists():
                errors.append(f"L'examen « {ex['title']} » existe déjà chez toi ({lineref(ex['line'])}). Renomme-le, ou coche « Autoriser les doublons ».")
        for c in contents:
            if Content.objects.filter(author=user, kind=c['kind'], title__iexact=c['title']).exists():
                errors.append(f"« {c['title']} » existe déjà chez toi ({lineref(c['line'])}). Renomme-le, ou coche « Autoriser les doublons ».")
    seen = {}
    for c in contents:
        k = (c['kind'], norm_name(c['title']))
        if k in seen:
            errors.append(f"{L(c['line'])} : « {c['title']} » est déjà dans l'import ({lineref(seen[k])}).")
        seen[k] = c['line']

    if errors:
        raise ImportErrors(errors)
    return {'exams': list(exams.values()), 'contents': contents,
            'new_subjects': sorted(cat.new_subjects.values()), 'new_tracks': sorted(cat.new_tracks.values()),
            'new_grades': sorted((f'{t} — {n}' if t else n) for t, n in cat.new_grades.values()),
            'catalog': cat, 'zf': zf, 'stats': {
                'exams': len(exams), 'questions': sum(len(e['questions']) for e in exams.values()),
                'courses': sum(c['kind'] == 'course' for c in contents), 'tds': sum(c['kind'] == 'td' for c in contents),
                'summaries': sum(c['kind'] == 'summary' for c in contents),
                'corrections': sum(c['kind'] == 'correction' for c in contents),
                'files': sum(1 for c in contents if c['file']), 'waiting': sum(1 for c in contents if c.get('expected')), 'empty': sum(1 for c in contents if not c['body'] and not c['file'])}}


def _file_for(plan, item, errors):
    info = item['file']
    if not info:
        return None
    data = plan['zf'].read(info)  # lecture en mémoire, jamais d'extraction sur disque
    name = item['file_name'].replace('\\', '/').rsplit('/', 1)[-1]
    upload = SimpleUploadedFile(name, data)
    try:
        validate_upload(upload)
    except ValidationError as exc:
        errors.append(f"{L(item['line'])} : fichier « {name} » refusé : {exc.messages[0]}")
        return None
    if is_image_name(name):
        return optimize_image(upload)
    return ContentFile(data, name=name)


def check_files(plan):
    """Valide le CONTENU réel de chaque fichier du ZIP (faux PDF, image corrompue…) avant d'écrire."""
    errors = []
    for item in plan['contents']:
        if item['file']:
            _file_for(plan, item, errors)
    if errors:
        raise ImportErrors(errors)


def apply_plan(user, plan, publish_after=False):
    """Écrit tout en une transaction. Retourne un résumé."""
    cat = plan['catalog']
    with transaction.atomic():
        created_subjects, created_grades, created_tracks = {}, {}, {}
        for key, name in cat.new_subjects.items():
            created_subjects[key] = Subject.objects.create(name=name, created_by=user)
        for key, name in cat.new_tracks.items():
            created_tracks[key] = Track.objects.create(name=name, created_by=user)
        top = (GradeLevel.objects.order_by('-order').values_list('order', flat=True).first() or 0)
        for (tkey, gkey), (tname, name) in cat.new_grades.items():
            top += 1
            track = (created_tracks.get(tkey) or cat.tracks.get(tkey)) if tkey else None
            created_grades[(tkey, gkey)] = GradeLevel.objects.create(name=name, order=top, track=track, created_by=user)

        def res(value, created):
            return created[value[1]] if isinstance(value, tuple) else value

        made_td, made_course = {}, {}
        made_items = []
        order = {'course': 0, 'td': 1, 'summary': 1, 'correction': 2}
        ordered = sorted(plan['contents'], key=lambda c: order[c['kind']])  # cours, puis TD, puis corrigés
        for item in ordered:
            file_errors = []
            obj = Content(kind=item['kind'], title=item['title'], slug=slugify(item['title'])[:200] or 'contenu',
                          description=item['description'], body=item['body'], price_dc=item['price'], author=user,
                          subject=res(item['subject'], created_subjects), country=item['country'],
                          grade_level=res(item['grade'], created_grades) if item['grade'] else None,
                          expected_file=item['file_name'] if item.get('expected') else '')
            if item['kind'] == 'correction':
                obj.td = item['td_obj'] or made_td[item['td_in_file']]
            if item['kind'] in ('td', 'summary') and (item.get('course_obj') or item.get('course_in_file')):
                obj.course = item['course_obj'] or made_course[item['course_in_file']]
            if item.get('chapter'):
                obj.chapter = Chapter.get_or_create_for(obj.subject, item['chapter'], grade=obj.grade_level, user=user)
            f = _file_for(plan, item, file_errors)
            if file_errors:
                raise ImportErrors(file_errors)
            if f is not None:
                obj.file.save(f.name, f, save=False)
            obj.save()
            made_items.append(obj)
            if item['kind'] == 'td':
                made_td[norm_name(item['title'])] = obj
            elif item['kind'] == 'course':
                made_course[norm_name(item['title'])] = obj

        for ex in plan['exams']:
            exam = Exam.objects.create(title=ex['title'], slug=slugify(ex['title'])[:200] or 'examen', author=user,
                                       subject=res(ex['subject'], created_subjects), country=ex['country'],
                                       grade_level=res(ex['grade'], created_grades) if ex['grade'] else None,
                                       duration_minutes=ex['duration'], passing_percent=ex['passing'],
                                       course=ex.get('course_obj') or made_course.get(ex.get('course_in_file')))
            made_items.append(exam)
            for pos, q in enumerate(ex['questions']):
                question = Question.objects.create(exam=exam, position=pos, text=q['text'], points=q['points'],
                                                   explanation=q['explanation'], grading_mode=q['mode'],
                                                   chapter=Chapter.get_or_create_for(exam.subject, q.get('chapter'), grade=exam.grade_level))
                Choice.objects.bulk_create([Choice(question=question, text=t, is_correct=ok, position=i)
                                            for i, (t, ok) in enumerate(q['choices'])])
    stats = plan['stats']
    if publish_after:
        from core import moderation
        res = moderation.process_many(made_items, moderation.request_publication, user=user)
        stats['published'], stats['pending'], stats['not_published'] = res['published'], res['pending'], res['skipped']
    return stats
