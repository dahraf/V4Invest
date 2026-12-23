package ir.v4.codal;

import android.app.Activity;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Starts collector.py on the phone and shows the page it serves on 127.0.0.1. */
public class MainActivity extends Activity {
    private static String address;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        WebView view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        view.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest request) {
                return !request.getUrl().toString().startsWith(address);
            }
        });
        setContentView(view);
        new Thread(() -> {
            synchronized (MainActivity.class) {
                if (address == null) {
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                    address = Python.getInstance().getModule("collector")
                            .callAttr("android", getFilesDir().getPath()).toString();
                }
            }
            runOnUiThread(() -> view.loadUrl(address));
        }).start();
    }
}
