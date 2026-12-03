"""Static registry of built-in HTTP modules; no arbitrary plug-in execution."""
from rk_domains.http_backups import BackupsHTTPMixin
from rk_domains.http_billing import BillingHTTPMixin
from rk_domains.http_client_billing import ClientBillingHTTPMixin
from rk_domains.http_calendar import CalendarHTTPMixin
from rk_domains.http_cases import CasesHTTPMixin
from rk_domains.http_documents import DocumentsHTTPMixin
from rk_domains.http_drafts import DraftsHTTPMixin
from rk_domains.http_entities import EntitiesHTTPMixin
from rk_domains.http_law import LawHTTPMixin
from rk_domains.http_search import SearchHTTPMixin
from rk_domains.http_tasks import TasksHTTPMixin
from rk_domains.http_workspace import WorkspaceHTTPMixin

DOMAIN_MIXINS = (ClientBillingHTTPMixin, BillingHTTPMixin, BackupsHTTPMixin, CalendarHTTPMixin, CasesHTTPMixin, DocumentsHTTPMixin, DraftsHTTPMixin, EntitiesHTTPMixin, LawHTTPMixin, SearchHTTPMixin, TasksHTTPMixin, WorkspaceHTTPMixin,)
