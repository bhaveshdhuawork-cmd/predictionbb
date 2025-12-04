# nifty_trade_gui.py
import tkinter as tk
from tkinter import ttk, scrolledtext
import threading
import queue
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# Import the logic from our original script
import nifty_trade_helper as nth

class TradeHelperApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Nifty Trade Helper")
        self.geometry("900x700")

        self.plot_frame = None
        self.canvas_widget = None
        self.fig = None

        # Queue for thread communication
        self.log_queue = queue.Queue()

        self._create_widgets()
        self.after(100, self.process_logs)

    def _create_widgets(self):
        # Main container
        main_frame = ttk.Frame(self, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        # --- Controls Frame ---
        controls_frame = ttk.LabelFrame(main_frame, text="Configuration", padding="10")
        controls_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        controls_frame.columnconfigure(1, weight=1)

        ttk.Label(controls_frame, text="Ticker:").grid(row=0, column=0, sticky=tk.W, padx=5)
        self.ticker_var = tk.StringVar(value=nth.TICKER)
        ttk.Entry(controls_frame, textvariable=self.ticker_var).grid(row=0, column=1, sticky=(tk.W, tk.E))

        ttk.Label(controls_frame, text="Interval:").grid(row=1, column=0, sticky=tk.W, padx=5)
        self.interval_var = tk.StringVar(value=nth.INTERVAL)
        interval_options = ['1m', '2m', '5m', '15m', '30m', '1h', '1d']
        ttk.Combobox(controls_frame, textvariable=self.interval_var, values=interval_options, state="readonly").grid(row=1, column=1, sticky=(tk.W, tk.E))

        ttk.Label(controls_frame, text="Lookback:").grid(row=2, column=0, sticky=tk.W, padx=5)
        self.lookback_var = tk.IntVar(value=nth.LOOKBACK_PERIODS)
        ttk.Spinbox(controls_frame, from_=10, to=500, textvariable=self.lookback_var).grid(row=2, column=1, sticky=(tk.W, tk.E))

        self.run_button = ttk.Button(controls_frame, text="Run Analysis", command=self.start_analysis_thread)
        self.run_button.grid(row=3, column=0, columnspan=2, pady=10)

        # --- Results Paned Window ---
        p_window = ttk.PanedWindow(main_frame, orient=tk.VERTICAL)
        p_window.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        main_frame.rowconfigure(1, weight=1)

        # --- Plot Frame (Top Pane) ---
        self.plot_frame = ttk.LabelFrame(p_window, text="Price Chart", padding="5")
        p_window.add(self.plot_frame, weight=3)

        # --- Log Frame (Bottom Pane) ---
        log_frame = ttk.LabelFrame(p_window, text="Log & Results", padding="5")
        p_window.add(log_frame, weight=1)
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, state='disabled', height=10)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        # Initialize empty plot
        self.init_plot()

    def log(self, message):
        """Adds a message to the log queue from any thread."""
        self.log_queue.put(message)

    def process_logs(self):
        """Processes messages from the log queue in the main GUI thread."""
        while not self.log_queue.empty():
            try:
                message = self.log_queue.get_nowait()
                self.log_text.config(state='normal')
                self.log_text.insert(tk.END, message + '\n')
                self.log_text.config(state='disabled')
                self.log_text.see(tk.END)
            except queue.Empty:
                pass
        self.after(100, self.process_logs)

    def init_plot(self):
        """Creates an empty placeholder plot."""
        if self.canvas_widget:
            self.canvas_widget.destroy()

        self.fig = plt.Figure(figsize=(10, 4), dpi=100)
        ax = self.fig.add_subplot(111)
        ax.set_title("NIFTY Price Chart")
        ax.set_xlabel("Time")
        ax.set_ylabel("Price")
        ax.grid(True)
        self.fig.tight_layout()

        canvas = FigureCanvasTkAgg(self.fig, master=self.plot_frame)
        self.canvas_widget = canvas.get_tk_widget()
        self.canvas_widget.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        canvas.draw()

    def update_plot(self, df, direction):
        """Updates the plot with new data."""
        self.init_plot() # Re-create the plot to clear old data
        ax = self.fig.get_axes()[0]

        closes = df['Close']
        slope, intercept, _ = nth.slope_from_prices(closes)
        reg_line = intercept + slope * np.arange(len(closes))

        ax.plot(df.index, closes.values, label='Close')
        ax.plot(df.index, reg_line, label=f'Linear Trend (slope={slope:.4f})', linestyle='--')
        ax.set_title(f"NIFTY Close ({self.interval_var.get()}) - Trend: {direction}")
        ax.legend()
        
        # Rotate x-axis labels for better readability
        for label in ax.get_xticklabels():
            label.set_rotation(15)
            label.set_ha('right')

        self.fig.canvas.draw()

    def start_analysis_thread(self):
        """Starts the analysis in a separate thread to avoid freezing the GUI."""
        self.run_button.config(state='disabled', text="Running...")
        self.log_text.config(state='normal')
        self.log_text.delete('1.0', tk.END)
        self.log_text.config(state='disabled')

        analysis_thread = threading.Thread(target=self.run_analysis_task, daemon=True)
        analysis_thread.start()

    def run_analysis_task(self):
        """The actual task that runs in the background thread."""
        try:
            ticker = self.ticker_var.get()
            interval = self.interval_var.get()
            lookback = self.lookback_var.get()

            self.log(f"--- Starting Analysis for {ticker} ---")
            self.log(f"Fetching {lookback} periods of '{interval}' data...")
            
            try:
                df = nth.get_nifty_prices_yfinance(ticker=ticker, period='5d', interval=interval, lookback=lookback)
            except Exception as e:
                self.log(f"ERROR fetching price data: {e}")
                self.analysis_finished()
                return

            closes = df['Close']
            slope, _, rvalue = nth.slope_from_prices(closes)
            self.log(f"Slope (price change per step): {slope:.6f}, R-value: {rvalue:.3f}")

            direction = "UP" if slope > 0 else ("DOWN" if slope < 0 else "NEUTRAL")
            self.log(f"Predicted short-term direction: {direction}")

            current_price = closes.iloc[-1]
            self.log(f"Current {ticker} price (latest close): {current_price:.2f}")

            # Fetch option chain
            option_df = None
            self.log("Fetching option chain from NSE...")
            try:
                oc_json = nth.get_nse_option_chain_scrape()
                option_df = nth.parse_option_chain_for_strikes(oc_json)
            except Exception as ex:
                self.log(f"WARNING: Failed to fetch option-chain from NSE: {ex}")

            if option_df is None or option_df.empty:
                self.log("No option chain available. Displaying trend only.")
            else:
                sel_row, reason = nth.choose_recommended_strike(option_df, current_price, direction=direction, preference="ATM")
                self.log(reason)
                if direction == "UP":
                    ce = sel_row.get('CE') or {}
                    ltp = ce.get('lastPrice', 'N/A')
                    oi = ce.get('openInterest', 'N/A')
                    self.log(f"Recommended CALL strike: {sel_row['strike']}, LTP: {ltp}, OI: {oi}")
                elif direction == "DOWN":
                    pe = sel_row.get('PE') or {}
                    ltp = pe.get('lastPrice', 'N/A')
                    oi = pe.get('openInterest', 'N/A')
                    self.log(f"Recommended PUT strike: {sel_row['strike']}, LTP: {ltp}, OI: {oi}")
                else:
                    self.log("Market neutral; consider waiting or using straddle/hedged strategies.")

            # Update plot in the main thread
            self.after(0, self.update_plot, df, direction)

        except Exception as e:
            self.log(f"An unexpected error occurred: {e}")
        finally:
            self.analysis_finished()

    def analysis_finished(self):
        """Callback to re-enable the button on the main thread."""
        def re_enable():
            self.run_button.config(state='normal', text="Run Analysis")
            self.log("--- Analysis Complete ---")
        
        self.after(0, re_enable)


if __name__ == "__main__":
    app = TradeHelperApp()
    app.mainloop()