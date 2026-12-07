from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path
from django.views.decorators.cache import cache_page

from content.sitemaps import BrowseSitemap, ChapterSitemap, ContentSitemap, ExamSitemap, StaticSitemap

SITEMAPS = {'static': StaticSitemap, 'browse': BrowseSitemap, 'chapters': ChapterSitemap, 'content': ContentSitemap, 'exams': ExamSitemap}

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('', include('accounts.urls')),
    path('', include('catalog.urls')),
    path('', include('wallet.urls')),
    path('', include('content.urls')),
    path('', include('exams.urls')),
    path('', include('imports.urls')),
    path('', include('engagement.urls')),
    path('', include('billing.urls')),
    path('', include('insights.urls')),
    path('', include('promo.urls')),
    path('', include('inbox.urls')),
    path('', include('analytics.urls')),
    path('api/', include('api.urls')),
    path('sitemap.xml', cache_page(3600)(sitemap), {'sitemaps': SITEMAPS}, name='sitemap'),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = 'core.views.error_404'
handler500 = 'core.views.error_500'
