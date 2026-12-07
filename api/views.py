from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import get_user_model
from django.utils import timezone
from accounts.models import DCTransaction, Referral, PromoCode
from accounts.services import DCService
from payments.models import DCPack, DCPackOrder, RechargeCode
from payments.services import ManualPaymentService, RechargeCodeService
from learning.models import Course, TD, ContentPurchase
from exams.models import Exam, ExamSession, Question
from exams.services import ExamCorrectionService, finalize_exam_attempt
from .serializers import (
    UserSerializer, UserRegisterSerializer, UserLoginSerializer,
    DCTransactionSerializer, WalletSerializer,
    DCPackSerializer, DCPackOrderSerializer, RechargeCodeSerializer,
    CourseSerializer, TDSerializer, ExamSerializer, ExamSessionSerializer,
    PromoCodeSerializer, ReferralSerializer,
    AdminCourseSerializer, AdminTDSerializer
)
from .validators import (
    validate_recharge_code, validate_promo_code, 
    validate_payment_method, validate_transaction_reference
)
import rest_framework.throttling

User = get_user_model()


class AuthViewSet(viewsets.ViewSet):
    """ViewSet pour l'authentification."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [rest_framework.throttling.AnonRateThrottle]
    throttle_scope = 'register'

    @action(detail=False, methods=['post'], throttle_scope='register')
    def register(self, request):
        """Inscription d'un nouvel utilisateur."""
        serializer = UserRegisterSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            token, created = Token.objects.get_or_create(user=user)
            return Response({
                'user': UserSerializer(user).data,
                'token': token.key
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'], throttle_scope='login')
    def login(self, request):
        """Connexion d'un utilisateur."""
        serializer = UserLoginSerializer(data=request.data)
        if serializer.is_valid():
            email = serializer.validated_data['email']
            password = serializer.validated_data['password']
            user = authenticate(request, username=email, password=password)
            if user:
                login(request, user)
                token, created = Token.objects.get_or_create(user=user)
                return Response({
                    'user': UserSerializer(user).data,
                    'token': token.key
                }, status=status.HTTP_200_OK)
            return Response(
                {'error': 'Email ou mot de passe incorrect'},
                status=status.HTTP_401_UNAUTHORIZED
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'])
    def logout(self, request):
        """Déconnexion de l'utilisateur."""
        if request.user.is_authenticated:
            try:
                request.user.auth_token.delete()
            except:
                pass
            logout(request)
            return Response({'message': 'Déconnexion réussie'}, status=status.HTTP_200_OK)
        return Response({'error': 'Non authentifié'}, status=status.HTTP_401_UNAUTHORIZED)

    @action(detail=False, methods=['get'])
    def me(self, request):
        """Obtenir les informations de l'utilisateur connecté."""
        if request.user.is_authenticated:
            return Response(UserSerializer(request.user).data)
        return Response({'error': 'Non authentifié'}, status=status.HTTP_401_UNAUTHORIZED)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """Statistiques de profil de l'utilisateur connecté (miroir de la page profil du site)."""
        if not request.user.is_authenticated:
            return Response({'error': 'Non authentifié'}, status=status.HTTP_401_UNAUTHORIZED)
        user = request.user
        sessions = ExamSession.objects.filter(user=user, is_completed=True)
        scored = [
            session for session in sessions
            if session.total_questions and session.total_questions > 0
        ]
        avg_score = round(
            sum((session.score / session.total_questions) * 100 for session in scored)
            / len(scored)
        ) if scored else 0
        return Response({
            'total_xp': user.total_xp,
            'level': user.level,
            'dc_balance': user.dc_balance,
            'streak_days': user.current_streak,
            'badges_count': user.badges.count(),
            'exams_taken': sessions.count(),
            'avg_score': avg_score,
        })


class LeaderboardViewSet(viewsets.ViewSet):
    """ViewSet pour le classement XP global."""
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        """Top 50 des utilisateurs par XP total, plus le rang de l'utilisateur courant."""
        top = list(
            User.objects.order_by('-total_xp', 'date_joined').values(
                'id', 'first_name', 'last_name', 'level', 'total_xp'
            )[:50]
        )
        my_rank = User.objects.filter(total_xp__gt=request.user.total_xp).count() + 1
        entries = []
        for position, entry in enumerate(top, start=1):
            last_part = f"{entry['last_name'][:1]}." if entry['last_name'] else ''
            entries.append({
                'position': position,
                'name': f"{entry['first_name']} {last_part}".strip(),
                'level': entry['level'],
                'total_xp': entry['total_xp'],
                'is_me': entry['id'] == request.user.id,
            })
        return Response({
            'entries': entries,
            'my_rank': my_rank,
            'my_xp': request.user.total_xp,
        })


class WalletViewSet(viewsets.ViewSet):
    """ViewSet pour le portefeuille DC."""
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        """Obtenir le solde et les transactions DC de l'utilisateur."""
        transactions = DCTransaction.objects.filter(user=request.user).order_by('-created_at')[:20]
        serializer = WalletSerializer({
            'dc_balance': request.user.dc_balance,
            'transactions': transactions
        })
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def apply_code(self, request):
        """Appliquer un code de recharge."""
        code = request.data.get('code')
        try:
            validate_recharge_code(code)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
        success, message, dc_amount = RechargeCodeService.redeem_code(request.user, code)
        if success:
            return Response({
                'message': message,
                'dc_amount': dc_amount,
                'new_balance': request.user.dc_balance
            }, status=status.HTTP_200_OK)
        return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)


class DCPackViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour les packs DC."""
    queryset = DCPack.objects.filter(is_active=True).order_by('order')
    serializer_class = DCPackSerializer
    permission_classes = [permissions.AllowAny]


class DCPackOrderViewSet(viewsets.ModelViewSet):
    """ViewSet pour les commandes de packs DC."""
    serializer_class = DCPackOrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DCPackOrder.objects.filter(user=self.request.user).order_by('-created_at')

    def create(self, request):
        """Créer une commande de paiement manuel."""
        pack_id = request.data.get('pack_id')
        payment_method = request.data.get('payment_method')
        transaction_reference = request.data.get('transaction_reference', '')
        
        if not pack_id or not payment_method:
            return Response(
                {'error': 'pack_id et payment_method requis'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            validate_payment_method(payment_method)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
        if payment_method in ['orange_money', 'wave', 'bank_transfer', 'cash']:
            try:
                validate_transaction_reference(transaction_reference)
            except Exception as e:
                return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            pack = DCPack.objects.get(id=pack_id, is_active=True)
        except DCPack.DoesNotExist:
            return Response({'error': 'Pack introuvable'}, status=status.HTTP_404_NOT_FOUND)
        
        order = ManualPaymentService.create_manual_order(
            user=request.user,
            pack=pack,
            payment_method=payment_method,
            transaction_reference=transaction_reference
        )
        
        return Response(DCPackOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class CourseViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour les cours."""
    queryset = Course.objects.filter(is_published=True).order_by('-created_at')
    serializer_class = CourseSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['request'] = self.request
        return context


class TDViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour les TD."""
    queryset = TD.objects.filter(is_published=True).order_by('-created_at')
    serializer_class = TDSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['request'] = self.request
        return context


class ExamViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour les examens."""
    queryset = Exam.objects.filter(is_active=True).order_by('-created_at')
    serializer_class = ExamSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    @action(detail=True, methods=['get'], permission_classes=[permissions.AllowAny])
    def flashcards(self, request, pk=None):
        """Renvoie les questions avec les bonnes réponses, pour le mode révision (sans session)."""
        if not request.user.is_authenticated:
            return Response(
                {'error': 'Non authentifié'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        exam = self.get_object()
        questions = exam.questions.prefetch_related('choices').order_by('order')
        return Response({
            'exam_id': exam.id,
            'exam_title': exam.title,
            'subject_name': exam.subject.name,
            'questions': [
                {
                    'id': question.id,
                    'text': question.text,
                    'choices': [
                        {
                            'id': choice.id,
                            'label': choice.label,
                            'text': choice.text,
                            'is_correct': choice.is_correct,
                        }
                        for choice in question.choices.all()
                    ],
                }
                for question in questions
            ],
        })

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def start(self, request, pk=None):
        """Démarre une session d'examen et renvoie les questions (sans les réponses)."""
        exam = self.get_object()
        user = request.user

        if exam.created_by_id == user.id:
            return Response(
                {'error': "Vous ne pouvez pas passer vos propres examens."},
                status=status.HTTP_403_FORBIDDEN,
            )

        questions = list(
            exam.questions.prefetch_related('choices').order_by('order')
        )
        if not questions:
            return Response(
                {'error': "Cet examen ne contient pas de questions disponibles."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        session = ExamSession.objects.create(user=user, exam=exam, is_completed=False)
        if exam.time_limit:
            session.time_remaining_seconds = exam.time_limit * 60
            session.save(update_fields=['time_remaining_seconds'])

        return Response({
            'session_id': session.id,
            'exam': ExamSerializer(exam, context={'request': request}).data,
            'time_remaining_seconds': session.time_remaining_seconds,
            'questions': [
                {
                    'id': question.id,
                    'text': question.text,
                    'order': question.order,
                    'choices': [
                        {'id': choice.id, 'label': choice.label, 'text': choice.text}
                        for choice in question.choices.all()
                    ],
                }
                for question in questions
            ],
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def submit(self, request, pk=None):
        """Soumet les réponses de la session en cours et renvoie la correction."""
        exam = self.get_object()
        user = request.user

        session = ExamSession.objects.filter(
            user=user, exam=exam, is_completed=False
        ).order_by('-started_at').first()
        if session is None:
            return Response(
                {'error': "Aucune session en cours pour cet examen. Démarrez l'examen d'abord."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if exam.time_limit and session.time_remaining_seconds is not None:
            elapsed = (timezone.now() - session.started_at).total_seconds()
            if elapsed > (exam.time_limit * 60) + 30:
                session.is_time_expired = True
                session.save(update_fields=['is_time_expired'])
                return Response(
                    {'error': "Le temps de l'examen a expiré."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        answers_data = request.data.get('answers')
        if not isinstance(answers_data, dict):
            return Response(
                {'error': "Format attendu : {'answers': {'<question_id>': [choice_id, ...]}}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        unanswered = [
            question.id for question in exam.questions.all()
            if not answers_data.get(str(question.id))
        ]
        if unanswered:
            return Response(
                {
                    'error': "Veuillez répondre à toutes les questions avant de soumettre.",
                    'unanswered_question_ids': unanswered,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            results = ExamCorrectionService.submit_exam(session, answers_data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        session.refresh_from_db()
        results = finalize_exam_attempt(user=user, exam=exam, session=session, results=results)

        return Response(results, status=status.HTTP_200_OK)


class ExamSessionViewSet(viewsets.ModelViewSet):
    """ViewSet pour les sessions d'examen."""
    serializer_class = ExamSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ExamSession.objects.filter(user=self.request.user).order_by('-started_at')


class PromoCodeViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour les codes promo."""
    queryset = PromoCode.objects.filter(is_active=True)
    serializer_class = PromoCodeSerializer
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['post'])
    def validate(self, request):
        """Valider un code promo."""
        code = request.data.get('code')
        if not code:
            return Response({'error': 'Code requis'}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            promo_code = PromoCode.objects.get(code=code)
        except PromoCode.DoesNotExist:
            return Response({'error': 'Code introuvable'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = PromoCodeSerializer(promo_code)
        return Response(serializer.data)


class ReferralViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet pour le parrainage."""
    serializer_class = ReferralSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Referral.objects.filter(referrer=self.request.user)

    @action(detail=False, methods=['get'])
    def my_code(self, request):
        """Obtenir le code de parrainage de l'utilisateur."""
        try:
            referral = Referral.objects.get(referrer=request.user)
            return Response({'referral_code': referral.referral_code})
        except Referral.DoesNotExist:
            return Response({'error': 'Code de parrainage introuvable'}, status=status.HTTP_404_NOT_FOUND)



class AdminViewSet(viewsets.ViewSet):
    """Vue d'ensemble d'administration (staff uniquement)."""
    permission_classes = [permissions.IsAdminUser]

    @action(detail=False, methods=['get'])
    def overview(self, request):
        from learning.models import Course, TD
        from exams.models import Exam
        return Response({
            'total_users': User.objects.count(),
            'total_courses': Course.objects.count(),
            'published_courses': Course.objects.filter(is_published=True).count(),
            'total_tds': TD.objects.count(),
            'published_tds': TD.objects.filter(is_published=True).count(),
            'total_exams': Exam.objects.count(),
            'active_exams': Exam.objects.filter(is_active=True).count(),
            'pending_orders': DCPackOrder.objects.filter(status='pending').count(),
            'completed_orders': DCPackOrder.objects.filter(status='completed').count(),
        })


class AdminContentMixin:
    """Publication / dépublication d'un contenu (staff uniquement)."""
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        queryset = self.model_class.objects.select_related('subject', 'author')
        published = self.request.query_params.get('published')
        if published is not None:
            queryset = queryset.filter(is_published=published.lower() == 'true')
        return queryset

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        content = self.get_object()
        content.is_published = True
        content.save(update_fields=['is_published'])
        return Response({'id': content.id, 'is_published': True, 'message': 'Contenu publié.'})

    @action(detail=True, methods=['post'])
    def unpublish(self, request, pk=None):
        content = self.get_object()
        content.is_published = False
        content.save(update_fields=['is_published'])
        return Response({'id': content.id, 'is_published': False, 'message': 'Contenu dépublié.'})


class AdminCourseViewSet(AdminContentMixin, viewsets.ReadOnlyModelViewSet):
    """Gestion admin des cours."""
    model_class = Course
    serializer_class = AdminCourseSerializer


class AdminTDViewSet(AdminContentMixin, viewsets.ReadOnlyModelViewSet):
    """Gestion admin des TD."""
    model_class = TD
    serializer_class = AdminTDSerializer


class AdminOrderViewSet(viewsets.ReadOnlyModelViewSet):
    """Gestion admin des commandes manuelles (validation, rejet)."""
    serializer_class = DCPackOrderSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        queryset = DCPackOrder.objects.select_related('user', 'pack')
        order_status = self.request.query_params.get('status')
        if order_status:
            queryset = queryset.filter(status=order_status)
        return queryset

    @action(detail=True, methods=['post'])
    def validate(self, request, pk=None):
        from payments.services import ManualPaymentService
        order = self.get_object()
        success, message = ManualPaymentService.validate_manual_payment(order.id)
        if not success:
            return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)
        order.refresh_from_db()
        return Response({'id': order.id, 'status': order.status, 'message': message})

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        from payments.services import ManualPaymentService
        order = self.get_object()
        success, message = ManualPaymentService.reject_manual_payment(order.id)
        if not success:
            return Response({'error': message}, status=status.HTTP_400_BAD_REQUEST)
        order.refresh_from_db()
        return Response({'id': order.id, 'status': order.status, 'message': message})
