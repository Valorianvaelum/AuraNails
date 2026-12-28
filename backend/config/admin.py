from django.contrib.admin.apps import AdminConfig


class AuraAdminConfig(AdminConfig):
    default_site = "config.admin_site.AuraAdminSite"
