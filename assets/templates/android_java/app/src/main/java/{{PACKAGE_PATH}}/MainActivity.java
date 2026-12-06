package {{ANDROID_IDENTIFIER}};

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

public class MainActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        TextView greeting = new TextView(this);
        greeting.setGravity(Gravity.CENTER);
        greeting.setText(getString(R.string.app_greeting));
        greeting.setTextSize(20f);

        setContentView(greeting);
    }
}
