package za.co.teamtrader.elleson.admin;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.UUID;

public final class MainActivity extends Activity {
 private static final String HOME="https://elleson.teamtrader.co.za/mobile/";
 private WebView web;
 private TextView status;
 private ValueCallback<Uri[]> upload;
 private int saveRequest=-1;
 private OutputStream saveStream;
 private Uri saveUri;
 private String saveToken="";
 private long savedBytes=0;
 private volatile boolean trusted=false;
 private boolean pageFailed=false;

 private boolean allowed(Uri uri) {
  return uri!=null && "https".equals(uri.getScheme()) && "elleson.teamtrader.co.za".equals(uri.getHost())
   && (uri.getPort()==-1 || uri.getPort()==443) && uri.getUserInfo()==null && uri.getPath()!=null && uri.getPath().startsWith("/mobile/");
 }
 @Override public void onCreate(Bundle saved) {
  super.onCreate(saved);
  LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(Color.rgb(9,19,31));
  root.setOnApplyWindowInsetsListener((v,insets)->{if(Build.VERSION.SDK_INT>=30){android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.ime());v.setPadding(bars.left,bars.top,bars.right,bars.bottom);}else{v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());}return insets;});
  LinearLayout bar=new LinearLayout(this);
  Button home=new Button(this);home.setText("Computers");home.setOnClickListener(v->web.loadUrl(HOME));
  Button reconnect=new Button(this);reconnect.setText("Reconnect");reconnect.setOnClickListener(v->web.reload());
  int barHeight=(int)(48*getResources().getDisplayMetrics().density);bar.addView(home,new LinearLayout.LayoutParams(0,barHeight,1));bar.addView(reconnect,new LinearLayout.LayoutParams(0,barHeight,1));root.addView(bar);
  status=new TextView(this);status.setTextColor(Color.rgb(160,184,199));status.setPadding(16,8,16,8);root.addView(status);
  web=new WebView(this);root.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
  WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);
  settings.setAllowFileAccess(false);settings.setAllowContentAccess(true);settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
  settings.setMediaPlaybackRequiresUserGesture(true);settings.setCacheMode(WebSettings.LOAD_NO_CACHE);settings.setSupportMultipleWindows(false);
  settings.setUserAgentString(settings.getUserAgentString()+" EllesonAdminAndroid/0.6.0");
  CookieManager.getInstance().setAcceptCookie(true);CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
  web.addJavascriptInterface(new SaveBridge(),"EllesonFiles");
  web.setWebViewClient(new WebViewClient(){
   @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){return !allowed(request.getUrl());}
   @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
    if(allowed(request.getUrl()))return null;
    return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",null,new ByteArrayInputStream(new byte[0]));
   }
   @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){trusted=false;pageFailed=false;status.setVisibility(View.VISIBLE);status.setText("Connecting…");}
   @Override public void onPageFinished(WebView view,String url){trusted=!pageFailed&&allowed(Uri.parse(url));if(!pageFailed)status.setVisibility(View.GONE);CookieManager.getInstance().flush();}
   @Override public void onReceivedSslError(WebView view,SslErrorHandler handler,SslError error){handler.cancel();trusted=false;pageFailed=true;status.setVisibility(View.VISIBLE);status.setText("The hub certificate could not be verified. Check the hub and reconnect.");}
   @Override public void onReceivedError(WebView view,WebResourceRequest request,WebResourceError error){if(request.isForMainFrame()){trusted=false;pageFailed=true;status.setVisibility(View.VISIBLE);status.setText("Cannot reach Elleson. Check your connection and tap Reconnect.");}}
  });
  web.setWebChromeClient(new WebChromeClient(){
   @Override public void onPermissionRequest(PermissionRequest request){request.deny();}
   @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params){
    if(!trusted){callback.onReceiveValue(null);return true;}
    if(upload!=null)upload.onReceiveValue(null);upload=callback;
    Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("*/*");intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
    try{startActivityForResult(intent,10);}catch(Exception e){upload.onReceiveValue(null);upload=null;status.setText("No file picker is available");status.setVisibility(View.VISIBLE);}return true;
   }
  });
  web.loadUrl(HOME);
 }
 private void saveReply(int request,String token,String error){
  try{JSONObject result=new JSONObject();if(error!=null)result.put("error",error);else result.put("token",token);
   web.evaluateJavascript("window.ellesonSaveResult&&window.ellesonSaveResult("+request+","+result.toString()+")",null);
  }catch(Exception ignored){}
 }
 @Override protected void onActivityResult(int request,int result,Intent data){
  super.onActivityResult(request,result,data);
  if(request==10&&upload!=null){ArrayList<Uri> uris=new ArrayList<>();if(result==RESULT_OK&&data!=null){if(data.getClipData()!=null){for(int i=0;i<Math.min(100,data.getClipData().getItemCount());i++){Uri uri=data.getClipData().getItemAt(i).getUri();if("content".equals(uri.getScheme()))uris.add(uri);}}else if(data.getData()!=null&&"content".equals(data.getData().getScheme()))uris.add(data.getData());}upload.onReceiveValue(uris.isEmpty()?null:uris.toArray(new Uri[0]));upload=null;}
  if(request==11){int pending=saveRequest;saveRequest=-1;if(result!=RESULT_OK||data==null||data.getData()==null||!trusted){saveReply(pending,null,"Save cancelled");return;}
   synchronized(this){try{Uri uri=data.getData();if(!"content".equals(uri.getScheme()))throw new Exception();saveStream=getContentResolver().openOutputStream(uri,"wt");if(saveStream==null)throw new Exception();saveUri=uri;saveToken=UUID.randomUUID().toString();savedBytes=0;saveReply(pending,saveToken,null);}catch(Exception e){saveReply(pending,null,"Could not open the selected file");}}
  }
 }
 private final class SaveBridge {
  @JavascriptInterface public void open(int request,String name){runOnUiThread(()->{
   synchronized(MainActivity.this){if(!trusted||saveStream!=null||saveRequest!=-1){saveReply(request,null,"Finish the current download first");return;}saveRequest=request;}
   Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("application/octet-stream");
   String safe=name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]","_");if(safe.length()>180)safe=safe.substring(0,180);intent.putExtra(Intent.EXTRA_TITLE,safe.isEmpty()?"download":safe);
   try{startActivityForResult(intent,11);}catch(Exception e){saveRequest=-1;saveReply(request,null,"No file picker is available");}
  });}
  @JavascriptInterface public String write(String token,String encoded){synchronized(MainActivity.this){
   if(!trusted||saveStream==null||!saveToken.equals(token))return "Download session ended";
   try{if(encoded.length()>350000)throw new Exception();byte[] bytes=Base64.decode(encoded,Base64.NO_WRAP);if(bytes.length>262144||savedBytes+bytes.length>2147483648L)throw new Exception();saveStream.write(bytes);savedBytes+=bytes.length;return "";}catch(Exception e){return "Could not save file data";}
  }}
  @JavascriptInterface public String close(String token){synchronized(MainActivity.this){if(saveStream==null||!saveToken.equals(token))return "Download session ended";try{saveStream.flush();saveStream.close();saveStream=null;saveUri=null;saveToken="";return "";}catch(Exception e){return "Could not finish saving the file";}}}
  @JavascriptInterface public void abort(String token){synchronized(MainActivity.this){if(!saveToken.equals(token))return;cleanupSave();}}
 }
 private synchronized void cleanupSave(){try{if(saveStream!=null)saveStream.close();}catch(Exception ignored){}try{if(saveUri!=null)DocumentsContract.deleteDocument(getContentResolver(),saveUri);}catch(Exception ignored){}saveStream=null;saveUri=null;saveToken="";}
 @Override public void onBackPressed(){if(web.canGoBack())web.goBack();else super.onBackPressed();}
 @Override protected void onPause(){super.onPause();web.onPause();web.evaluateJavascript("if(typeof stopAudio==='function')stopAudio();",null);}
 @Override protected void onResume(){super.onResume();if(web!=null)web.onResume();}
 @Override protected void onDestroy(){trusted=false;cleanupSave();if(upload!=null)upload.onReceiveValue(null);if(web!=null){web.removeJavascriptInterface("EllesonFiles");web.destroy();}super.onDestroy();}
}
