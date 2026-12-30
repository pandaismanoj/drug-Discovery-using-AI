package com.example.drugdiscovery;

import android.app.Activity;
import android.os.Bundle;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private EditText serverUrl;
    private EditText smilesInput;
    private EditText targetInput;
    private Button screenButton;
    private TextView output;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        ScrollView scroll = new ScrollView(this);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(18);
        layout.setPadding(padding, padding, padding, padding);
        scroll.addView(layout);

        TextView title = new TextView(this);
        title.setText("Drug Discovery Agent");
        title.setTextSize(24);
        layout.addView(title, matchWrap());

        addLabel(layout, "Agent server URL");
        serverUrl = addInput(layout, "http://10.0.2.2:8000", false);

        addLabel(layout, "Target (optional)");
        targetInput = addInput(layout, "e.g. ADRB1", false);

        addLabel(layout, "SMILES (one molecule per line)");
        smilesInput = addInput(layout, "CC(=O)Oc1ccccc1C(=O)O", true);
        smilesInput.setMinLines(4);
        smilesInput.setGravity(android.view.Gravity.TOP | android.view.Gravity.START);

        screenButton = new Button(this);
        screenButton.setText("Screen molecules");
        layout.addView(screenButton, matchWrap());

        output = new TextView(this);
        output.setText("Connect to your agent API, then screen one or more SMILES.");
        output.setTextSize(14);
        output.setTextIsSelectable(true);
        layout.addView(output, matchWrap());

        setContentView(scroll);
        screenButton.setOnClickListener(view -> screenMolecules());
    }

    private void screenMolecules() {
        List<String> smiles = new ArrayList<>();
        for (String line : smilesInput.getText().toString().split("\\r?\\n")) {
            String value = line.trim();
            if (!value.isEmpty()) {
                smiles.add(value);
            }
        }
        if (smiles.isEmpty()) {
            output.setText("Enter at least one SMILES string.");
            return;
        }
        if (smiles.size() > 50) {
            output.setText("Screen at most 50 molecules at a time.");
            return;
        }

        String base = serverUrl.getText().toString().trim().replaceAll("/+$", "");
        if (!base.startsWith("http://") && !base.startsWith("https://")) {
            output.setText("Server URL must start with http:// or https://.");
            return;
        }
        String target = targetInput.getText().toString().trim();
        screenButton.setEnabled(false);
        output.setText("Screening...");

        executor.execute(() -> {
            try {
                JSONObject request = new JSONObject();
                request.put("smiles", new JSONArray(smiles));
                if (!target.isEmpty()) {
                    request.put("target", target);
                }
                String response = postJson(base + "/screen", request.toString());
                JSONObject report = new JSONObject(response);
                String pretty = report.toString(2);
                runOnUiThread(() -> output.setText(pretty));
            } catch (Exception exception) {
                runOnUiThread(() -> output.setText("Request failed: " + exception.getMessage()));
            } finally {
                runOnUiThread(() -> screenButton.setEnabled(true));
            }
        });
    }

    private String postJson(String endpoint, String body) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(endpoint).openConnection();
        connection.setRequestMethod("POST");
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(120000);
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(bytes.length);
        try {
            try (OutputStream stream = connection.getOutputStream()) {
                stream.write(bytes);
            }
            int status = connection.getResponseCode();
            InputStream stream = status >= 200 && status < 300
                    ? connection.getInputStream() : connection.getErrorStream();
            if (stream == null) {
                throw new IllegalStateException("Server returned HTTP " + status);
            }
            StringBuilder response = new StringBuilder();
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    response.append(line);
                }
            }
            if (status < 200 || status >= 300) {
                throw new IllegalStateException("HTTP " + status + ": " + response);
            }
            return response.toString();
        } finally {
            connection.disconnect();
        }
    }

    private void addLabel(LinearLayout parent, String text) {
        TextView label = new TextView(this);
        label.setText(text);
        label.setTextSize(16);
        label.setPadding(0, dp(14), 0, dp(4));
        parent.addView(label, matchWrap());
    }

    private EditText addInput(LinearLayout parent, String hint, boolean multiLine) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setSingleLine(!multiLine);
        if (multiLine) {
            input.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                    | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE
                    | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        }
        parent.addView(input, matchWrap());
        return input;
    }

    private LinearLayout.LayoutParams matchWrap() {
        return new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }
}
