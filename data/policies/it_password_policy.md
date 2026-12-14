# IT Password and Access Security Policy (IT-POL-001)

Effective Date: January 1, 2026  
Owner: Information Security & IT Operations  

## 1. Password Length and Complexity
- Standard corporate Single Sign-On (SSO) passwords must be at least **14 characters long**.
- Privileged administrative and production infrastructure accounts require a minimum of **16 characters**.
- Passwords must combine uppercase letters, lowercase letters, numbers, and special symbols. Common dictionary words, employee names, and any of the **last 10 previously used passwords** are blocked.

## 2. Password Rotation and Account Lockout
- Standard SSO passwords protected by Multi-Factor Authentication (MFA) do **not** expire on a fixed schedule; however, passwords must be changed immediately if compromise is suspected.
- Privileged service and break-glass administrator credentials must be rotated every **90 days**.
- Accounts automatically lock for **15 minutes** after **5 consecutive failed login attempts**. For urgent unlocks, contact the IT Service Desk via verified video/ticket identity check.

## 3. Multi-Factor Authentication (MFA)
- **MFA is mandatory** for all corporate email, SSO, VPN, cloud consoles, and Git repositories.
- Approved MFA methods are **FIDO2 hardware security keys** (e.g., YubiKey) or **Time-based One-Time Password (TOTP)** authenticator apps.
- **SMS-based OTP is deprecated** and prohibited for accessing production infrastructure or sensitive HR/finance portals.

## 4. Password Managers and Credential Hygiene
- All work credentials must be stored in the company-approved enterprise password manager (**1Password Enterprise**).
- Never share passwords over Slack, email, or chat, and never hardcode API keys, tokens, or database passwords in source code repositories.
