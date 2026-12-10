<#-- OAN Ethiopia staff sign-in. A whole page of its own; the other login pages come from keycloak.v2. -->
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <title>Staff Sign In | OpenAgriNet Ethiopia</title>
  <link rel="icon" href="${url.resourcesPath}/img/oan-logo.png">
  <link rel="stylesheet" href="${url.resourcesPath}/css/oan.css">
</head>
<body>
  <svg class="trail" viewBox="0 0 1200 120" preserveAspectRatio="none" aria-hidden="true">
    <path d="M0 60 C 250 100, 450 90, 700 55 S 1050 20, 1200 50" fill="none" stroke="currentColor" stroke-width="2" stroke-dasharray="10 8"/>
  </svg>

  <main>
    <section class="intro">
      <div class="ministry">
        <span class="seal" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M2 22 16 8"/>
            <path d="M3.47 12.53 5 11l1.53 1.53a3.5 3.5 0 0 1 0 4.94L5 19l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z"/>
            <path d="M7.47 8.53 9 7l1.53 1.53a3.5 3.5 0 0 1 0 4.94L9 15l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z"/>
            <path d="M11.47 4.53 13 3l1.53 1.53a3.5 3.5 0 0 1 0 4.94L13 11l-1.53-1.53a3.5 3.5 0 0 1 0-4.94Z"/>
            <path d="M20 2h2v2a4 4 0 0 1-4 4h-2V6a4 4 0 0 1 4-4Z"/>
          </svg>
        </span>
        <div>
          <p class="ministry-name">Ministry of Agriculture</p>
          <p class="ministry-country">Federal Democratic Republic of Ethiopia</p>
        </div>
      </div>

      <h1>Welcome to OpenAgriNet Ethiopia</h1>

      <div class="about">
        <p class="portal">OpenAgriNet — Staff Portal</p>
        <p class="tagline">Your gateway to access OAN modules and functionality.</p>
      </div>

      <p class="official">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M20 13c0 5-3.5 7.5-8 9-4.5-1.500-8-4-8-9V5l8-3 8 3Z"/><path d="m9 12 2 2 4-4"/>
        </svg>
        Official Portal - Secure Access
      </p>
    </section>

    <section class="signin">
      <div class="signin-box">
        <span class="badge">Staff Sign-In</span>
        <div class="card">
          <div class="brand">
            <img src="${url.resourcesPath}/img/oan-logo.png" alt="OAN" width="125" height="44">
            <span>Ethiopia</span>
          </div>
          <h2>Log in to your account</h2>

          <#if message?has_content && (message.type != 'warning' || !isAppInitiatedAction??)>
            <p class="alert alert-${message.type}" role="alert">${kcSanitize(message.summary)?no_esc}</p>
          <#elseif messagesPerField.existsError('username','password')>
            <p class="alert alert-error" role="alert">${kcSanitize(messagesPerField.getFirstError('username','password'))?no_esc}</p>
          </#if>

          <#if realm.password>
            <form id="kc-form-login" action="${url.loginAction}" method="post">
              <#if !usernameHidden??>
                <label for="username">Email address</label>
                <input id="username" name="username" type="text" value="${(login.username!'')}" placeholder="Enter your email address" autocomplete="username" autofocus required>
              </#if>

              <label for="password">Password</label>
              <div class="password">
                <input id="password" name="password" type="password" placeholder="••••••••" autocomplete="current-password" required>
                <button type="button" id="toggle-password" aria-label="Show password" aria-pressed="false">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M2 12s3.500-7 10-7 10 7 10 7-3.500 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>
                  </svg>
                </button>
              </div>

              <div class="options">
                <#if realm.rememberMe && !usernameHidden??>
                  <label class="remember">
                    <input id="rememberMe" name="rememberMe" type="checkbox" <#if login.rememberMe??>checked</#if>>
                    Remember me
                  </label>
                </#if>
                <#if realm.resetPasswordAllowed>
                  <a href="${url.loginResetCredentialsUrl}">Forgot password?</a>
                </#if>
              </div>

              <input type="hidden" name="credentialId" <#if auth?? && auth.selectedCredential?has_content>value="${auth.selectedCredential}"</#if>>
              <button type="submit" name="login" class="submit">Log In</button>
            </form>
          </#if>

          <#if social?? && social.providers?has_content>
            <div class="providers">
              <#list social.providers as p>
                <a href="${p.loginUrl}">Continue with ${p.displayName!p.alias}</a>
              </#list>
            </div>
          </#if>

          <p class="powered">Powered by OAN</p>
        </div>
      </div>
    </section>
  </main>

  <script>
    (function () {
      var button = document.getElementById('toggle-password');
      var input = document.getElementById('password');
      if (!button || !input) return;
      button.addEventListener('click', function () {
        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        button.setAttribute('aria-pressed', String(show));
        button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      });
    })();
  </script>
</body>
</html>
