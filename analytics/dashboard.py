import csv
from datetime import timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.models import User
from content.models import Content
from exams.models import Exam

from .models import Pageview, SearchQuery


def _days(request):
    try:
        return min(max(int(request.GET.get('jours', 30)), 7), 180)
    except ValueError:
        return 30


def build(days):
    since = timezone.now() - timedelta(days=days)
    views = Pageview.objects.filter(created_at__gte=since)
    per_day = {r['d']: r for r in views.annotate(d=TruncDate('created_at')).values('d').annotate(pv=Count('id'), vis=Count('visitor', distinct=True))}
    signups = {r['d']: r['n'] for r in User.objects.filter(date_joined__gte=since).annotate(d=TruncDate('date_joined')).values('d').annotate(n=Count('id'))}
    series = []
    today = timezone.localdate()
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        row = per_day.get(d, {})
        series.append({'day': d, 'pv': row.get('pv', 0), 'visitors': row.get('vis', 0), 'signups': signups.get(d, 0)})
    top_ids = views.exclude(obj_type='').values('obj_type', 'obj_id').annotate(n=Count('id')).order_by('-n')[:15]
    titles = {('content', c.pk): c.title for c in Content.objects.filter(pk__in=[r['obj_id'] for r in top_ids if r['obj_type'] == 'content'])}
    titles.update({('exam', e.pk): e.title for e in Exam.objects.filter(pk__in=[r['obj_id'] for r in top_ids if r['obj_type'] == 'exam'])})
    top_pages = [{'title': titles.get((r['obj_type'], r['obj_id']), f"{r['obj_type']} #{r['obj_id']}"), 'type': r['obj_type'], 'n': r['n']} for r in top_ids]
    searches = SearchQuery.objects.filter(created_at__gte=since)
    max_pv = max([s['pv'] for s in series] + [1])
    for s in series:
        s['pct'] = round(100 * s['pv'] / max_pv)
    return {
        'days': days, 'series': series,
        'total_pv': sum(s['pv'] for s in series), 'total_signups': sum(s['signups'] for s in series),
        'visitor_days': sum(s['visitors'] for s in series),
        'top_pages': top_pages,
        'top_routes': list(views.values('route').annotate(n=Count('id')).order_by('-n')[:10]),
        'referrers': list(views.exclude(referrer_host='').values('referrer_host').annotate(n=Count('id')).order_by('-n')[:10]),
        'campaigns': list(views.exclude(utm_source='').values('utm_source', 'utm_medium', 'utm_campaign').annotate(n=Count('id')).order_by('-n')[:10]),
        'devices': list(views.exclude(device='').values('device').annotate(n=Count('id')).order_by('-n')),
        'top_searches': list(searches.values('q', 'scope').annotate(n=Count('id')).order_by('-n')[:15]),
        'missing': list(searches.filter(results=0).values('q', 'scope').annotate(n=Count('id')).order_by('-n')[:15]),
    }


@staff_member_required
def audience(request):
    ctx = build(_days(request))
    ctx['title'] = "Audience"
    return render(request, 'analytics/audience.html', ctx)


@staff_member_required
def export_csv(request):
    data = build(_days(request))
    resp = HttpResponse(content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="audience-decel.csv"'
    w = csv.writer(resp)
    w.writerow(['jour', 'pages_vues', 'visiteurs_du_jour', 'inscriptions'])
    for s in data['series']:
        w.writerow([s['day'].isoformat(), s['pv'], s['visitors'], s['signups']])
    return resp
