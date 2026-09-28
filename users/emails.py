from django.conf import settings
from django.core.mail import EmailMultiAlternatives

BRAND_GREEN = "#059669"
BRAND_GREEN_DARK = "#064E3B"
INK = "#1C1917"
MUTED = "#78716C"
PAGE_BG = "#F3EFE7"


def _password_reset_html(username: str, reset_link: str) -> str:
    return f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:0;background-color:{PAGE_BG};font-family:'Segoe UI',Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:{PAGE_BG};padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;width:100%;background-color:#FFFFFF;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(5,150,105,0.12);">
            <tr>
              <td align="center" style="background-color:{BRAND_GREEN};background-image:linear-gradient(135deg,{BRAND_GREEN_DARK} 0%,{BRAND_GREEN} 60%,#10B981 100%);padding:32px 24px;">
                <span style="display:inline-block;font-size:20px;font-weight:700;letter-spacing:0.5px;color:#FFFFFF;">FOMEC</span>
                <div style="margin-top:4px;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:rgba(255,255,255,0.8);">
                  Find On-road Mechanical &amp; Emergency Care
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding:36px 32px 28px;">
                <h1 style="margin:0 0 16px;font-size:19px;line-height:1.3;color:{INK};">Reset your password</h1>
                <p style="margin:0 0 8px;font-size:14.5px;line-height:1.6;color:{INK};">Hi {username},</p>
                <p style="margin:0 0 24px;font-size:14.5px;line-height:1.6;color:{MUTED};">
                  Someone requested a password reset for your FOMEC account. If this was you, set a new password
                  below — this link expires once used or after a short while for your security.
                </p>
                <table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 24px;">
                  <tr>
                    <td align="center" style="border-radius:10px;background-color:{BRAND_GREEN};">
                      <a href="{reset_link}" style="display:inline-block;padding:13px 32px;font-size:14.5px;font-weight:700;color:#FFFFFF;text-decoration:none;border-radius:10px;">
                        Set new password
                      </a>
                    </td>
                  </tr>
                </table>
                <p style="margin:0 0 8px;font-size:12.5px;line-height:1.6;color:{MUTED};">
                  Or copy and paste this link into your browser:
                </p>
                <p style="margin:0 0 24px;padding:10px 12px;background-color:#F5F1E8;border-radius:8px;font-size:12px;line-height:1.5;color:{MUTED};word-break:break-all;">
                  {reset_link}
                </p>
                <p style="margin:0;font-size:13px;line-height:1.6;color:{MUTED};">
                  If you didn&rsquo;t request this, you can safely ignore this email — your password won&rsquo;t change.
                </p>
              </td>
            </tr>
            <tr>
              <td align="center" style="padding:20px 24px;border-top:1px solid #E7E1D6;">
                <p style="margin:0;font-size:11.5px;color:{MUTED};">&copy; 2026 FOMEC &middot; Roadside assistance, Ghana</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def send_password_reset_email(user, reset_link: str) -> None:
    text_body = (
        f"Hi {user.username},\n\n"
        "Someone requested a password reset for your FOMEC account. "
        f"If this was you, set a new password here:\n\n{reset_link}\n\n"
        "If you didn't request this, you can safely ignore this email."
    )
    message = EmailMultiAlternatives(
        subject="Reset your FOMEC password",
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    message.attach_alternative(_password_reset_html(user.username, reset_link), "text/html")
    message.send()


def _verification_submitted_html(username: str, admin_url: str) -> str:
    return f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:0;background-color:{PAGE_BG};font-family:'Segoe UI',Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:{PAGE_BG};padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;width:100%;background-color:#FFFFFF;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(5,150,105,0.12);">
            <tr>
              <td align="center" style="background-color:{BRAND_GREEN};background-image:linear-gradient(135deg,{BRAND_GREEN_DARK} 0%,{BRAND_GREEN} 60%,#10B981 100%);padding:32px 24px;">
                <span style="display:inline-block;font-size:20px;font-weight:700;letter-spacing:0.5px;color:#FFFFFF;">FOMEC</span>
                <div style="margin-top:4px;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:rgba(255,255,255,0.8);">
                  Find On-road Mechanical &amp; Emergency Care
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding:36px 32px 28px;">
                <h1 style="margin:0 0 16px;font-size:19px;line-height:1.3;color:{INK};">New identity verification submitted</h1>
                <p style="margin:0 0 24px;font-size:14.5px;line-height:1.6;color:{MUTED};">
                  <strong style="color:{INK};">{username}</strong> just submitted identity documents (Ghana Card
                  front/back and driver&rsquo;s licence) for review. Review and approve or reject in the admin.
                </p>
                <table role="presentation" cellpadding="0" cellspacing="0" style="margin:0;">
                  <tr>
                    <td align="center" style="border-radius:10px;background-color:{BRAND_GREEN};">
                      <a href="{admin_url}" style="display:inline-block;padding:13px 32px;font-size:14.5px;font-weight:700;color:#FFFFFF;text-decoration:none;border-radius:10px;">
                        Review in admin
                      </a>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td align="center" style="padding:20px 24px;border-top:1px solid #E7E1D6;">
                <p style="margin:0;font-size:11.5px;color:{MUTED};">&copy; 2026 FOMEC &middot; Roadside assistance, Ghana</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def send_owner_verification_submitted_email(user, admin_url: str) -> None:
    if not settings.ADMIN_EMAIL:
        return
    message = EmailMultiAlternatives(
        subject="New owner verification submitted",
        body=f"{user.username} submitted identity documents for review.\n\n{admin_url}",
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[settings.ADMIN_EMAIL],
    )
    message.attach_alternative(_verification_submitted_html(user.username, admin_url), "text/html")
    message.send()
