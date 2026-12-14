"""Sign-in with Microsoft 365 (Entra ID) via Frappe's built-in Office 365 social login.

Run once per site, as the frappe user, with the client secret in the environment
(never on the command line):

    BORGEL_SSO_CLIENT_SECRET=... bench --site <site> execute borgel_erp.borgel_erp.sso.configure \
        --kwargs '{"client_id": "<app id>", "tenant_id": "<tenant id>", "users": ["a@borgel.com"]}'

Entra ID app registration (Cloud Shell, once per environment):

    az ad app create --display-name "Borgel ERP <Env>" --sign-in-audience AzureADMyOrg \
        --web-redirect-uris https://<host>/api/method/frappe.integrations.oauth2_logins.login_via_office365
    az ad sp create --id <app id>
    # delegated Graph scopes openid, profile, email, User.Read - without them Entra answers AADSTS650056
    az ad app permission add --id <app id> --api 00000003-0000-0000-c000-000000000000 --api-permissions \
        37f7f235-527c-4136-accd-4a02d197296e=Scope 14dad69e-099b-42c9-810b-d002981feec1=Scope \
        64a6cdd6-aab1-4aaf-94b8-3cc8405e90d0=Scope e1fe6dd8-ba31-4d61-89e7-88639da4683d=Scope
    az ad app permission grant --id <app id> --api 00000003-0000-0000-c000-000000000000 \
        --scope "openid profile email User.Read"

Design:
- Token and authorize endpoints are tenant-specific, so only accounts of the own tenant can sign in
  (the app registration is single-tenant as well).
- Sign-ups are denied: only users that already exist in the ERP can sign in. Users come from
  Personio later; until then they are created here.
- The Administrator password login stays enabled as an emergency access.
"""

import json
import os

import frappe

PROVIDER = "office_365"
DEFAULT_ROLES = (
	"System Manager",
	"Accounts Manager",
	"Sales Manager",
	"Purchase Manager",
	"Projects Manager",
	"Stock Manager",
)


def configure(client_id: str, tenant_id: str, users: list[str] | None = None, roles: list[str] | None = None):
	secret = os.environ.get("BORGEL_SSO_CLIENT_SECRET")
	if not secret:
		frappe.throw("BORGEL_SSO_CLIENT_SECRET is not set")
	if frappe.conf.get("host_name", "").startswith("http://"):
		frappe.throw("host_name must use https for Microsoft sign-in")

	base = f"https://login.microsoftonline.com/{tenant_id}"
	key = (
		frappe.get_doc("Social Login Key", PROVIDER)
		if frappe.db.exists("Social Login Key", PROVIDER)
		else frappe.new_doc("Social Login Key")
	)
	key.update(
		{
			"social_login_provider": "Office 365",
			"provider_name": "Office 365",
			"enable_social_login": 1,
			"client_id": client_id,
			"client_secret": secret,
			"base_url": base,
			"custom_base_url": 1,
			"authorize_url": f"{base}/oauth2/authorize",
			"access_token_url": f"{base}/oauth2/token",
			"redirect_url": "/api/method/frappe.integrations.oauth2_logins.login_via_office365",
			"auth_url_data": json.dumps({"response_type": "code", "scope": "openid"}),
			"sign_ups": "Deny",
		}
	)
	key.save(ignore_permissions=True)

	created = [_ensure_user(email, roles or DEFAULT_ROLES) for email in (users or [])]
	frappe.db.commit()
	return {"provider": key.name, "users": created}


def _ensure_user(email: str, roles) -> str:
	email = email.strip().lower()
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		local = email.split("@")[0]
		first, _, last = local.replace("_", ".").partition(".")
		user = frappe.new_doc("User")
		user.update(
			{
				"email": email,
				"first_name": first.title() or email,
				"last_name": last.title(),
				"user_type": "System User",
				"send_welcome_email": 0,
				"enabled": 1,
			}
		)
	existing = {r.role for r in user.get("roles", [])}
	for role in roles:
		if role not in existing and frappe.db.exists("Role", role):
			user.append("roles", {"role": role})
	user.save(ignore_permissions=True)
	return user.name
