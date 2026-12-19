package com.nepseelite.research;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import android.webkit.*;
import java.net.URI;
import java.util.Locale;

public final class MainActivity extends Activity {
    private LinearLayout root;
    private WebView web;
    private URI origin;
    private TextView status;
    private AlertDialog authDialog;
    private int authChallenges;

    static URI validatedOrigin(String raw) {
        try {
            URI u = new URI(raw.trim());
            if (!"https".equalsIgnoreCase(u.getScheme()) || u.getHost() == null
                    || u.getRawUserInfo() != null || u.getRawQuery() != null
                    || u.getRawFragment() != null || u.getPort() == 0 || u.getPort() > 65535
                    || !(u.getRawPath().isEmpty() || "/".equals(u.getRawPath())
                        || "/terminal".equals(u.getRawPath()) || "/terminal/".equals(u.getRawPath()))) return null;
            return new URI("https", null, u.getHost().toLowerCase(Locale.ROOT), u.getPort(), null, null, null);
        } catch (Exception e) { return null; }
    }
    static int port(URI u) { return u.getPort() == -1 ? 443 : u.getPort(); }
    boolean sameOrigin(String raw) {
        try {
            URI u = new URI(raw);
            return origin != null && "https".equalsIgnoreCase(u.getScheme())
                && u.getRawUserInfo() == null && origin.getHost().equalsIgnoreCase(u.getHost())
                && port(origin) == port(u);
        } catch (Exception e) { return false; }
    }
    int dp(int n) { return (int)(n * getResources().getDisplayMetrics().density + .5f); }
    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        showSetup();
    }
    void showSetup() {
        destroyWeb();
        origin = null;
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(24),dp(32),dp(24),dp(24));
        root.setBackgroundColor(Color.rgb(245,248,252));
        setContentView(root);
        TextView title = new TextView(this);
        title.setText("NEPSE ELITE"); title.setTextSize(30); root.addView(title);
        TextView description = new TextView(this);
        description.setText("Research terminal • Android beta\n\nEnter your authorized HTTPS staging server. Read-only preview; transaction writes are not supported. No market data is bundled. AI/BUY remains disabled on the qualified research deployment.");
        description.setTextSize(16); root.addView(description);
        EditText address = new EditText(this);
        address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setHint("https://your-server.example");
        root.addView(address);
        Button connect = new Button(this);
        connect.setText("Connect to research terminal"); root.addView(connect);
        status = new TextView(this); root.addView(status);
        connect.setOnClickListener(v -> {
            URI target = validatedOrigin(address.getText().toString());
            if (target == null) { status.setText("Enter a valid HTTPS server origin. HTTP and embedded credentials are not accepted."); return; }
            new AlertDialog.Builder(this).setTitle("Verify server address")
                .setMessage("Connect to " + target + "? Only enter credentials for a server you own or trust.")
                .setNegativeButton("Cancel",null).setPositiveButton("Connect",(d,w)->open(target)).show();
        });
    }
    void open(URI target) {
        origin = target; authChallenges = 0;
        root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); setContentView(root);
        LinearLayout bar = new LinearLayout(this);
        Button home = new Button(this); home.setText("Disconnect");
        home.setOnClickListener(v -> showSetup()); bar.addView(home);
        Button refresh = new Button(this); refresh.setText("Refresh");
        refresh.setOnClickListener(v -> { if(web != null) web.reload(); }); bar.addView(refresh);
        root.addView(bar);
        status = new TextView(this); status.setText("Connecting securely…"); root.addView(status);
        web = new WebView(this);
        web.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        WebView.setWebContentsDebuggingEnabled(false);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false); s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false); s.setAllowUniversalAccessFromFileURLs(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setSupportMultipleWindows(false); s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setSaveFormData(false); s.setGeolocationEnabled(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest req) {
                // Preview only: deny mutation requests, including portfolio writes.
                // Server-side read-only authorization is still mandatory for qualification.
                if (!sameOrigin(req.getUrl().toString()) || !("GET".equals(req.getMethod()) || "HEAD".equals(req.getMethod()))) {
                    return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked", java.util.Collections.emptyMap(), new java.io.ByteArrayInputStream(new byte[0]));
                }
                return null;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest request) {
                if (!sameOrigin(request.getUrl().toString())) {
                    if (request.isForMainFrame()) status.setText("External navigation blocked. Open publisher links separately in your browser.");
                    return true;
                }
                return false;
            }
            @Override public void onReceivedSslError(WebView v, SslErrorHandler handler, SslError error) {
                handler.cancel(); status.setText("TLS certificate rejected. Connection blocked.");
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError error) {
                if (req.isForMainFrame()) status.setText("Server unavailable. Check your connection and authorized server address.");
            }
            @Override public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse error) {
                if (req.isForMainFrame()) status.setText("Server returned HTTP " + error.getStatusCode() + ". Verify access.");
            }
            @Override public void onPageStarted(WebView v,String url,android.graphics.Bitmap icon) {
                if (!sameOrigin(url)) { v.stopLoading(); status.setText("Untrusted navigation blocked."); }
                else status.setText("Connecting to " + origin.getHost());
            }
            @Override public void onReceivedHttpAuthRequest(WebView v,HttpAuthHandler handler,String host,String realm) {
                if (origin == null || !origin.getHost().equalsIgnoreCase(host) || web != v
                    || ++authChallenges > 3 || authDialog != null) { handler.cancel(); return; }
                LinearLayout fields = new LinearLayout(MainActivity.this); fields.setOrientation(LinearLayout.VERTICAL);
                EditText user = new EditText(MainActivity.this); user.setHint("Username"); user.setSingleLine(true);
                EditText pass = new EditText(MainActivity.this); pass.setHint("Password");
                pass.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
                fields.addView(user); fields.addView(pass);
                authDialog = new AlertDialog.Builder(MainActivity.this).setTitle("Sign in to " + host)
                    .setView(fields).setNegativeButton("Cancel",(d,w)->handler.cancel())
                    .setPositiveButton("Sign in",(d,w)->{
                        if(web == v && origin != null && origin.getHost().equalsIgnoreCase(host))
                            handler.proceed(user.getText().toString(),pass.getText().toString());
                        else handler.cancel();
                        pass.setText("");
                    }).setOnCancelListener(d->handler.cancel()).create();
                authDialog.setOnDismissListener(d->{pass.setText(""); authDialog=null;});
                authDialog.show();
            }
        });
        root.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        web.loadUrl(origin.toASCIIString()+"/terminal/");
    }
    void destroyWeb() {
        if(authDialog != null) authDialog.cancel();
        if(web != null) {
            web.stopLoading(); web.clearHistory(); web.clearCache(true);
            web.clearFormData();
            if(web.getParent() instanceof android.view.ViewGroup) ((android.view.ViewGroup)web.getParent()).removeView(web);
            web.destroy(); web=null;
            WebViewDatabase.getInstance(this).clearHttpAuthUsernamePassword();
            CookieManager.getInstance().removeAllCookies(null);
            WebStorage.getInstance().deleteAllData();
        }
    }
    @Override public void onBackPressed() {
        if(web != null && web.canGoBack()) web.goBack();
        else if(web != null) showSetup();
        else super.onBackPressed();
    }
    @Override protected void onDestroy() { destroyWeb(); super.onDestroy(); }
}
