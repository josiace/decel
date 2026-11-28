from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import ContributorProfile, User
from catalog.models import Subject
from content import services as content_services
from content.models import Content
from core import rules
from exams import services as exam_services
from exams.models import Attempt, Choice, Exam, Question
from wallet import services as wallet

from . import services
from .models import ExamReward, ProgressStats, UserBadge, XPEvent


def mk(email, first='Awa', last='Diallo'):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name=first, last_name=last)


class Base(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(name='Anatomie')
        self.author = mk('prof@t.ml', 'Prof', 'Traoré')
        ContributorProfile.objects.create(user=self.author)
        self.student = mk('eleve@t.ml')

    def exam(self, n=5, title='Partiel', author=None):
        e = Exam.objects.create(title=title, subject=self.subject, author=author or self.author, status='published', passing_percent=50)
        for i in range(n):
            q = Question.objects.create(exam=e, text=f'Q{i}', points=1, position=i)
            Choice.objects.create(question=q, text='Juste', is_correct=True, position=0)
            Choice.objects.create(question=q, text='Faux', is_correct=False, position=1)
        return e

    def play(self, exam, right, user=None):
        """Passe l'examen en répondant juste à `right` questions et faux aux autres."""
        user = user or self.student
        attempt, _ = exam_services.start_attempt(user, exam)
        for i, q in enumerate(exam.questions.all()):
            target = q.choices.get(is_correct=(i < right))
            exam_services.save_answer(attempt, q.pk, [target.pk])
        return exam_services.submit(attempt)

    def xp(self, user=None):
        p = ProgressStats.objects.filter(user=user or self.student).first()
        return p.xp if p else 0

    def balance(self, user=None):
        return wallet.get_balance(user or self.student)


class LevelTests(TestCase):
    def test_level_curve(self):
        self.assertEqual([services.level_for(x) for x in (0, 99, 100, 399, 400, 900, 1600)], [1, 1, 2, 2, 3, 4, 5])
        self.assertEqual(services.level_progress(0), (1, 0, 100, 0))
        self.assertEqual(services.level_progress(250), (2, 150, 300, 50))

    def test_level_thresholds_are_consistent(self):
        for lvl in range(1, 40):
            self.assertEqual(services.level_for(services.xp_for_level(lvl)), lvl)
            self.assertEqual(services.level_for(services.xp_for_level(lvl + 1) - 1), lvl)


class XPTests(Base):
    def test_award_is_once_per_key_and_validated(self):
        self.assertTrue(services.award_xp(self.student, 10, 'cours', 'k1'))
        self.assertFalse(services.award_xp(self.student, 10, 'cours', 'k1'))
        for bad in (0, -5, 1.5, True, None):
            self.assertFalse(services.award_xp(self.student, bad, 'x', f'bad{bad}'))
        self.assertEqual(self.xp(), 10)
        self.assertEqual(XPEvent.objects.count(), 1)

    def test_content_completion_gives_xp_once_by_kind(self):
        course = Content.objects.create(kind='course', title='C', subject=self.subject, author=self.author, body='x', status='published')
        td = Content.objects.create(kind='td', title='T', subject=self.subject, author=self.author, body='x', status='published')
        content_services.mark_completed(self.student, course)
        content_services.mark_completed(self.student, course)
        content_services.mark_completed(self.student, td)
        self.assertEqual(self.xp(), rules.XP_COURSE_READ + rules.XP_TD_COMPLETED)

    def test_author_gets_nothing_for_own_content(self):
        c = Content.objects.create(kind='course', title='C', subject=self.subject, author=self.author, body='x', status='published')
        content_services.mark_completed(self.author, c)
        self.assertEqual(self.xp(self.author), 0)

    def test_broken_receiver_never_breaks_reading(self):
        c = Content.objects.create(kind='course', title='C', subject=self.subject, author=self.author, body='x', status='published')
        with mock.patch('engagement.services.on_content_completed', side_effect=RuntimeError('boom')):
            self.assertTrue(content_services.mark_completed(self.student, c))

    def test_broken_receiver_never_breaks_exam_submission(self):
        e = self.exam()
        with mock.patch('engagement.services.on_exam_submitted', side_effect=RuntimeError('boom')):
            a = self.play(e, 5)
        self.assertEqual(a.status, 'submitted')


class StreakTests(Base):
    def at(self, day_offset):
        return mock.patch('engagement.services.timezone.localdate', return_value=timezone.localdate() + timedelta(days=day_offset))

    def test_streak_grows_resets_and_keeps_best(self):
        for offset, key in ((0, 'a'), (1, 'b'), (2, 'c')):
            with self.at(offset):
                services.award_xp(self.student, 5, 'x', key)
        s = ProgressStats.objects.get(user=self.student)
        self.assertEqual((s.streak_current, s.streak_best), (3, 3))
        with self.at(5):
            services.award_xp(self.student, 5, 'x', 'd')
        s.refresh_from_db()
        self.assertEqual((s.streak_current, s.streak_best), (1, 3))

    def test_same_day_twice_counts_once(self):
        services.award_xp(self.student, 5, 'x', 'a')
        services.award_xp(self.student, 5, 'x', 'b')
        self.assertEqual(ProgressStats.objects.get(user=self.student).streak_current, 1)

    def test_stale_streak_displays_zero(self):
        services.award_xp(self.student, 5, 'x', 'a')
        s = ProgressStats.objects.get(user=self.student)
        self.assertEqual(services.effective_streak(s), 1)
        self.assertEqual(services.effective_streak(s, today=timezone.localdate() + timedelta(days=2)), 0)
        self.assertEqual(services.effective_streak(s, today=timezone.localdate() + timedelta(days=1)), 1)


class ExamXPTests(Base):
    def test_xp_only_on_first_attempt_and_per_correct_answer(self):
        e = self.exam()
        daily = rules.XP_DAILY_CHALLENGE   # le défi du jour s'ajoute une seule fois par jour
        self.play(e, 3)
        self.assertEqual(self.xp(), 3 * rules.XP_PER_CORRECT_ANSWER + daily)
        self.play(e, 5)
        self.assertEqual(self.xp(), 3 * rules.XP_PER_CORRECT_ANSWER + daily)   # refaire ne rapporte pas d'XP

    def test_blank_submission_gives_nothing(self):
        e = self.exam()
        a, _ = exam_services.start_attempt(self.student, e)
        exam_services.submit(a)
        self.assertEqual((self.xp(), self.balance()), (0, 0))
        self.assertFalse(ProgressStats.objects.filter(user=self.student).exists())

    def test_author_gets_nothing_on_own_exam(self):
        e = self.exam()
        self.play(e, 5, user=self.author)
        self.assertEqual((self.xp(self.author), self.balance(self.author)), (0, 0))

    def test_all_wrong_still_counts_the_day_and_only_gives_the_daily_challenge(self):
        self.play(self.exam(), 0)
        s = ProgressStats.objects.get(user=self.student)
        self.assertEqual((s.xp, s.streak_current), (rules.XP_DAILY_CHALLENGE, 1))   # aucune XP de bonnes réponses


class RewardTests(Base):
    def test_first_pass_pays_and_below_threshold_does_not(self):
        e = self.exam()
        self.play(e, 2)                    # 40 % < 50 %
        self.assertEqual(self.balance(), 0)
        self.play(e, 3)                    # 60 % : premier paiement
        self.assertEqual(self.balance(), rules.EXAM_REWARD_DC)

    def test_only_real_progress_pays_again_with_max_three(self):
        e = self.exam(n=10)
        self.play(e, 6)                    # 60 % : payé
        self.play(e, 6)                    # même note : non
        self.play(e, 7)                    # 70 % : +10 points : payé
        self.play(e, 7)                    # non
        self.play(e, 8)                    # 80 % : payé (3e)
        self.play(e, 10)                   # 100 % : plafond de 3 atteint
        self.assertEqual(self.balance(), 3 * rules.EXAM_REWARD_DC)
        self.assertEqual(ExamReward.objects.count(), 3)

    def test_one_extra_point_is_not_progress(self):
        e = self.exam(n=20)
        self.play(e, 12)                   # 60 %
        self.play(e, 13)                   # 65 % : moins de 10 points d'écart
        self.assertEqual(self.balance(), rules.EXAM_REWARD_DC)

    def test_short_exams_pay_nothing(self):
        self.play(self.exam(n=rules.EXAM_REWARD_MIN_QUESTIONS - 1), 4)
        self.assertEqual(self.balance(), 0)
        self.assertGreater(self.xp(), 0)   # mais l'XP est donnée

    def test_daily_cap(self):
        per_day = rules.EXAM_REWARD_DAILY_CAP_DC // rules.EXAM_REWARD_DC
        for i in range(per_day + 2):
            self.play(self.exam(title=f'E{i}'), 5)
        self.assertEqual(self.balance(), rules.EXAM_REWARD_DAILY_CAP_DC)

    def test_cap_resets_next_day(self):
        per_day = rules.EXAM_REWARD_DAILY_CAP_DC // rules.EXAM_REWARD_DC
        for i in range(per_day):
            self.play(self.exam(title=f'E{i}'), 5)
        ExamReward.objects.update(created_at=timezone.now() - timedelta(days=1))
        self.play(self.exam(title='Demain'), 5)
        self.assertEqual(self.balance(), (per_day + 1) * rules.EXAM_REWARD_DC)

    def test_same_attempt_is_never_paid_twice(self):
        e = self.exam()
        a = self.play(e, 5)
        self.assertEqual(services.reward_exam(a), 0)
        services.on_exam_submitted(a)
        self.assertEqual(self.balance(), rules.EXAM_REWARD_DC)

    def test_reward_shows_in_wallet_ledger(self):
        self.play(self.exam(), 5)
        tx = self.student.wallet.transactions.get()
        self.assertEqual((tx.kind, tx.amount), ('reward', rules.EXAM_REWARD_DC))


class BadgeTests(Base):
    def codes(self):
        return set(UserBadge.objects.filter(user=self.student).values_list('code', flat=True))

    def test_exam_badges(self):
        self.play(self.exam(), 5)
        self.assertTrue({'first_exam', 'first_pass', 'perfect'} <= self.codes())

    def test_failing_gives_only_first_exam(self):
        self.play(self.exam(), 1)
        self.assertEqual(self.codes(), {'first_exam'})

    def test_reading_badges(self):
        for i in range(10):
            c = Content.objects.create(kind='course', title=f'C{i}', subject=self.subject, author=self.author, body='x', status='published')
            content_services.mark_completed(self.student, c)
        self.assertTrue({'first_read', 'reader_10'} <= self.codes())

    def test_streak_and_level_badges(self):
        ProgressStats.objects.create(user=self.student, xp=1600, streak_best=7)
        services.check_badges(self.student)
        self.assertTrue({'streak_3', 'streak_7', 'level_5'} <= self.codes())

    def test_badges_are_not_duplicated(self):
        self.play(self.exam(), 5)
        before = UserBadge.objects.count()
        services.check_badges(self.student)
        self.assertEqual(UserBadge.objects.count(), before)


class LeaderboardTests(Base):
    def setUp(self):
        super().setUp()
        self.users = {n: mk(f'{n}@t.ml', n.title(), 'Ndiaye') for n in ('aa', 'bb', 'cc', 'dd')}
        for (n, u), xp in zip(self.users.items(), (50, 30, 30, 10)):
            services.award_xp(u, xp, 'x', f'k-{n}')

    def test_order_ties_and_names(self):
        lines, _ = services.leaderboard('week')
        self.assertEqual([(r, n) for r, n, _, _ in lines], [(1, 'Aa N.'), (2, 'Bb N.'), (2, 'Cc N.'), (4, 'Dd N.')])

    def test_hidden_users_are_excluded_everywhere(self):
        ProgressStats.objects.filter(user=self.users['aa']).update(show_in_leaderboard=False)
        for period in ('week', 'total'):
            lines, mine = services.leaderboard(period, me=self.users['aa'])
            self.assertNotIn('Aa N.', [n for _, n, _, _ in lines])
            self.assertIsNone(mine)

    def test_week_window_and_total(self):
        XPEvent.objects.filter(user=self.users['aa']).update(created_at=timezone.now() - timedelta(days=8))
        week, _ = services.leaderboard('week')
        total, _ = services.leaderboard('total')
        self.assertNotIn('Aa N.', [n for _, n, _, _ in week])
        self.assertEqual(total[0][1], 'Aa N.')

    def test_my_rank_beyond_the_top(self):
        _, mine = services.leaderboard('total', limit=2, me=self.users['dd'])
        self.assertEqual(mine, (4, 10))

    def test_display_name_never_exposes_email_or_full_surname(self):
        u = mk('secret@t.ml', 'Fanta', 'Coulibaly')
        self.assertEqual(services.display_name(u), 'Fanta C.')
        self.assertEqual(services.display_name(User(first_name='', last_name='')), 'Étudiant')


class RecommendationTests(Base):
    def test_weak_subject_first_and_done_exams_last(self):
        bio = Subject.objects.create(name='Biologie')
        weak_exam = self.exam(title='Anat 1')
        other = Exam.objects.create(title='Bio 1', subject=bio, author=self.author, status='published')
        for i in range(2):
            q = Question.objects.create(exam=other, text='q', position=i)
            Choice.objects.create(question=q, text='a', is_correct=True)
            Choice.objects.create(question=q, text='b')
        self.play(weak_exam, 1)                                     # 20 % en Anatomie
        fresh = self.exam(title='Anat 2')
        Content.objects.create(kind='course', title='Cours Anat', subject=self.subject, author=self.author, body='x', status='published')
        Content.objects.create(kind='course', title='Cours Bio', subject=bio, author=self.author, body='x', status='published')
        reco = services.recommend(self.student)
        self.assertIn('Anatomie', reco['reason'])
        titles = [e.title for e in reco['exams']]
        self.assertEqual(titles[0], 'Anat 2')                      # pas encore passé : d'abord
        self.assertNotIn('Bio 1', titles)
        self.assertEqual([c.title for c in reco['contents']], ['Cours Anat'])
        self.assertEqual(fresh.title, 'Anat 2')

    def test_new_user_gets_recent_items_and_never_own_or_drafts(self):
        self.exam(title='Publié')
        Exam.objects.create(title='Brouillon', subject=self.subject, author=self.author, status='draft')
        Content.objects.create(kind='course', title='Mon cours', subject=self.subject, author=self.student, body='x', status='published')
        reco = services.recommend(self.student)
        self.assertEqual([e.title for e in reco['exams']], ['Publié'])
        self.assertEqual(reco['contents'], [])

    def test_completed_content_is_not_recommended(self):
        c = Content.objects.create(kind='course', title='Fini', subject=self.subject, author=self.author, body='x', status='published')
        content_services.mark_completed(self.student, c)
        self.assertEqual(services.recommend(self.student)['contents'], [])


class ViewTests(Base):
    def test_pages_require_login(self):
        for name in ('progress', 'leaderboard'):
            self.assertEqual(self.client.get(reverse(f'engagement:{name}')).status_code, 302)
        self.assertEqual(self.client.post(reverse('engagement:visibility')).status_code, 302)

    def test_progress_page_and_new_badge_flag_cleared(self):
        self.play(self.exam(), 5)
        self.client.force_login(self.student)
        r = self.client.get(reverse('engagement:progress'))
        self.assertContains(r, 'Nouveau !')
        self.assertContains(r, 'noindex')
        self.assertNotContains(self.client.get(reverse('engagement:progress')), 'Nouveau !')

    def test_leaderboard_page_and_toggle(self):
        self.play(self.exam(), 5)
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('engagement:leaderboard')), 'Awa D.')
        self.client.post(reverse('engagement:visibility'), {'next': '/classement/'})
        self.assertNotContains(self.client.get(reverse('engagement:leaderboard')), 'Awa D.')
        self.assertEqual(self.client.get(reverse('engagement:leaderboard') + '?periode=total').status_code, 200)

    def test_open_redirect_blocked_on_toggle(self):
        self.client.force_login(self.student)
        r = self.client.post(reverse('engagement:visibility'), {'next': 'https://evil.example'})
        self.assertRedirects(r, reverse('engagement:progress'))

    def test_toggle_requires_post(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('engagement:visibility')).status_code, 405)

    def test_nav_shows_progress_tab(self):
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse('accounts:accueil')), 'Analyses')


import threading

from django.db import connection
from django.test import TransactionTestCase, skipUnlessDBFeature


class RewardConcurrencyTests(TransactionTestCase):
    """PostgreSQL seulement : 12 remises simultanées sur 12 examens différents ne doivent jamais dépasser
    le plafond de DC par jour (le verrou sur la ligne de progression sérialise les paiements)."""

    @skipUnlessDBFeature('has_select_for_update')
    def test_parallel_submissions_respect_daily_cap(self):
        subject = Subject.objects.create(name='Anatomie')
        author = mk('prof@t.ml', 'Prof', 'T')
        student = mk('eleve@t.ml')
        attempts = []
        for i in range(12):
            e = Exam.objects.create(title=f'E{i}', subject=subject, author=author, status='published')
            for j in range(5):
                q = Question.objects.create(exam=e, text='q', position=j)
                Choice.objects.create(question=q, text='ok', is_correct=True)
                Choice.objects.create(question=q, text='ko')
            a, _ = exam_services.start_attempt(student, e)
            for q in e.questions.all():
                exam_services.save_answer(a, q.pk, [q.choices.get(is_correct=True).pk])
            attempts.append(exam_services._submit(a)[0])

        def go(attempt):
            try:
                services.reward_exam(attempt)
            finally:
                connection.close()

        threads = [threading.Thread(target=go, args=(a,)) for a in attempts]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(wallet.get_balance(student), rules.EXAM_REWARD_DAILY_CAP_DC)
        self.assertEqual(ExamReward.objects.count(), rules.EXAM_REWARD_DAILY_CAP_DC // rules.EXAM_REWARD_DC)


class BadgeCatalogTests(TestCase):
    def test_every_badge_icon_exists_in_the_self_hosted_icon_set(self):
        from pathlib import Path
        from django.conf import settings
        from .badges import BADGES
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'icons.css').read_text()
        for code, _n, _d, icon, _c in BADGES:
            self.assertIn(f'.{icon}', css, f'icône manquante pour le badge {code}')

    def test_badge_codes_are_unique_and_short(self):
        from .badges import BADGES
        codes = [b[0] for b in BADGES]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue(all(len(c) <= 30 for c in codes))


class ChaptersToReviewTests(TestCase):
    def setUp(self):
        from catalog.models import Country, GradeLevel, Subject, Track
        from exams.models import Attempt, Chapter, Exam
        from django.utils import timezone
        self.now = timezone.now()
        self.u = User.objects.create_user('rev@t.ml', 'Secret-pass-123', first_name='R', last_name='R')
        au = User.objects.create_user('auth-rev@t.ml', 'Secret-pass-123', first_name='A', last_name='A')
        t = Track.objects.create(name='T', order=0)
        g = GradeLevel.objects.create(name='G', track=t, order=0)
        s = Subject.objects.create(name='S')
        c = Country.objects.get_or_create(code='ML', defaults={'name': 'Mali'})[0]
        self.mk = lambda name, got, days: self._attempt(name, got, days, s, g, c, au)

    def _attempt(self, name, got, days_ago, s, g, c, au):
        from exams.models import Attempt, Chapter, Exam
        from datetime import timedelta
        ch, _ = Chapter.objects.get_or_create(subject=s, grade_level=g, name=name, defaults={'number': 1, 'created_by': au})
        ex = Exam.objects.create(title=f'E {name}', subject=s, grade_level=g, country=c, chapter=ch, author=au,
                                 duration_minutes=10, status=Exam.Status.PUBLISHED, published_at=self.now)
        a = Attempt.objects.create(user=self.u, exam=ex, status=Attempt.Status.SUBMITTED,
                                   score_half=got, max_half=10, submitted_at=self.now - timedelta(days=days_ago))
        return ch

    def test_weak_first_then_due_review_and_recent_good_ignored(self):
        from engagement.services import chapters_to_review
        self.mk('Faible', 4, 1)       # 40 % → à renforcer
        self.mk('Ancien', 9, 5)       # 90 %, 1 passage, > 3 j → à revoir
        self.mk('Récent', 9, 1)       # 90 % mais trop tôt → rien
        out = chapters_to_review(self.u, now=self.now)
        self.assertEqual([(d['chapter'].name, d['kind']) for d in out], [('Faible', 'weak'), ('Ancien', 'review')])

    def test_accueil_shows_block_only_with_items(self):
        self.client.login(username='rev@t.ml', password='Secret-pass-123')
        self.assertNotContains(self.client.get('/accueil/'), 'À réviser')
        self.mk('Faible', 3, 0)
        r = self.client.get('/accueil/')
        self.assertContains(r, 'À réviser')
        self.assertContains(r, 'refais le QCM')


class ReferralAndShareTests(TestCase):
    def setUp(self):
        from catalog.models import Country, GradeLevel, Subject, Track
        self.inviter = User.objects.create_user('parrain@t.ml', 'Secret-pass-123', first_name='Awa', last_name='P')
        self.author = User.objects.create_user('auteur-ref@t.ml', 'Secret-pass-123', first_name='A', last_name='A')
        s = Subject.objects.create(name='Sref')
        self.exam = Exam.objects.create(title='QCM ref', subject=s, author=self.author, duration_minutes=10,
                                        status=Exam.Status.PUBLISHED, published_at=timezone.now())
        for i in range(5):
            q = Question.objects.create(exam=self.exam, position=i + 1, text=f'Q{i}', points=1)
            Choice.objects.create(question=q, position=0, text='ok', is_correct=True)
            Choice.objects.create(question=q, position=1, text='non', is_correct=False)

    def _register(self, ref=None):
        url = '/inscription/' + (f'?ref={ref}' if ref else '')
        return self.client.post(url, {'first_name': 'Fils', 'last_name': 'F', 'email': 'filleul@t.ml', 'password1': 'Sup3r-secret-pass',
                                      'password2': 'Sup3r-secret-pass', 'accept_terms': 'on', **self._grade()})

    def _grade(self):
        from catalog.models import GradeLevel, Track
        t, _ = Track.objects.get_or_create(name='TRef', defaults={'order': 0})
        g, _ = GradeLevel.objects.get_or_create(name='GRef', track=t, defaults={'order': 0})
        return {'grade_level': g.pk}

    def _take(self, user, all_right=True):
        a, _ = exam_services.start_attempt(user, self.exam)
        for q in self.exam.questions.all():
            ch = q.choices.filter(is_correct=all_right).first()
            a.answers.update_or_create(question=q, defaults={'selected': [ch.pk]})
        return exam_services.submit(a)

    def test_invitation_page_and_register_link_inviter(self):
        from engagement import referral
        code = referral.ensure_code(self.inviter)
        r = self.client.get(f'/invitation/{code}/')
        self.assertContains(r, 'Awa t')
        self._register()   # la session garde le code
        u = User.objects.get(email='filleul@t.ml')
        self.assertEqual(u.referred_by, self.inviter)

    def test_unknown_code_redirects_home(self):
        self.assertEqual(self.client.get('/invitation/ZZZZZZZ/').status_code, 302)

    def test_reward_only_after_first_real_exam_and_only_once(self):
        from engagement import referral
        from wallet.services import get_balance
        code = referral.ensure_code(self.inviter)
        self._register(ref=code)
        u = User.objects.get(email='filleul@t.ml')
        self.assertEqual(get_balance(self.inviter), 0)   # créer un compte ne rapporte rien
        self._take(u)
        self.assertEqual(get_balance(self.inviter), 50)
        self.assertGreaterEqual(get_balance(u), 25)
        before = get_balance(self.inviter)
        self._take(u)
        self.assertEqual(get_balance(self.inviter), before)

    def test_blank_exam_does_not_trigger_reward(self):
        from engagement import referral
        from wallet.services import get_balance
        self._register(ref=referral.ensure_code(self.inviter))
        u = User.objects.get(email='filleul@t.ml')
        a, _ = exam_services.start_attempt(u, self.exam)
        exam_services.submit(a)
        self.assertEqual(get_balance(self.inviter), 0)

    def test_share_page_image_and_bad_token(self):
        from engagement.views import share_token
        u = User.objects.create_user('sh@t.ml', 'Secret-pass-123', first_name='Moussa', last_name='S')
        a = self._take(u)
        t = share_token(a)
        r = self.client.get(f'/partage/{t}/')
        self.assertContains(r, 'Moussa a eu 100 %')
        self.assertContains(r, 'og:image')
        img = self.client.get(f'/partage/{t}/image.png')
        self.assertEqual(img['Content-Type'], 'image/png')
        self.assertTrue(img.content.startswith(b'\x89PNG'))
        self.assertEqual(self.client.get('/partage/nimporte-quoi/').status_code, 404)

    def test_result_shows_progress_and_daily_challenge(self):
        from engagement.services import daily_challenge
        u = User.objects.create_user('pr@t.ml', 'Secret-pass-123', first_name='P', last_name='R')
        self.client.login(username='pr@t.ml', password='Secret-pass-123')
        self.assertFalse(daily_challenge(u)['done'])
        a1 = self._take(u, all_right=False)
        self.assertTrue(daily_challenge(u)['done'])
        self.assertContains(self.client.get(reverse('exams:result', args=[a1.pk])), 'Premier passage')
        a2 = self._take(u)
        self.assertContains(self.client.get(reverse('exams:result', args=[a2.pk])), 'Ta progression')

    def test_invite_page_needs_login_and_shows_link(self):
        self.assertEqual(self.client.get('/inviter/').status_code, 302)
        self.client.login(username='parrain@t.ml', password='Secret-pass-123')
        self.assertContains(self.client.get('/inviter/'), '/invitation/')
