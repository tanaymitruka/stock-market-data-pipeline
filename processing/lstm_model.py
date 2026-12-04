import torch
import torch.nn as nn
import numpy as np
import pandas as pd

class StockLSTM(nn.Module):
    # (Features, batch_size, lstm_layers, dropout)
    def __init__(self, input_size: int = 3, hidden_size: int = 64, num_layers: int = 2, dropout: float = 0.2):
        super(StockLSTM, self).__init__()   # Initialize the parent as a Torch Module

        self.hidden_size = hidden_size
        self.num_layers = num_layers

        # LSTM Layer
        # batch_first = True => input shape is (Batch, sequence, features)
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout
        )

        # Linear Layer
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x):
        # x shape: (Batch_Size, 30 days, 3 features)

        out, _ = self.lstm(x)
        # out shape: (Batch_Size, 30 days, 64 signals)

        last_day_signal = out[:, -1, :]  # shape: (Batch_Size, 64)

        # Get the final price through the linear layer
        predicted_price = self.fc(last_day_signal)  # shape: (Batch_Size, 1)

        return predicted_price

def prep_stock_data(df :pd.DataFrame, lookback = 30, test_ratio = 0.2):

    df = df.copy()
    if "VWAP" not in df.columns:

        df["VWAP"] = (df["High"] + df["Low"] + df["Close"]) / 3.0

    features = ["Close", "Volume", "VWAP"]
    data = df[features].values.astype(np.float32)

    #Data Normalization
    min_data = data.min(axis=0)
    max_data = data.max(axis=0)

    scaled_data = (data-min_data)/(max_data-min_data+1e-8)      #Avoid Zero division error

    closed_min = min_data[0]
    closed_max = max_data[0]

    #Sliding Windows:
    X, y = [], []
    for i in range(len(scaled_data) - lookback):

        #X: [Close, Volume, VWAP] of 30 consecutive days
        X.append(scaled_data[i : i+lookback])

        #y: Close price on day 31
        y.append(scaled_data[i+lookback, 0])

    X = np.array(X) #shape: (No. of windows, 30 days, 3 features)
    y = np.array(y) #shape: (No. of windows)

    #No Data leakage:
    split_index = int(len(X)*(1.0-test_ratio))

    X_train, X_test = X[:split_index], X[split_index:]
    y_train, y_test  = y[:split_index], y[split_index:]

    #NumPy arrays to PyTorch Tensors
    X_train_tensor = torch.tensor(X_train, dtype=torch.float32)
    y_train_tensor = torch.tensor(y_train, dtype=torch.float32).unsqueeze(1)   #shape: (N,1)


    X_test_tensor = torch.tensor(X_test, dtype=torch.float32)
    y_test_tensor = torch.tensor(y_test, dtype=torch.float32).unsqueeze(1)   #shape: (N,1)

    return X_train_tensor, y_train_tensor, X_test_tensor, y_test_tensor, (closed_min, closed_max)

def train_model(model, X_train, y_train, X_test, y_test, epochs = 50, lr = 0.001):

    criterion = nn.MSELoss()    #Loss func. : (Predicted - Actual)^2
    optimizer = torch.optim.Adam(model.parameters(), lr = lr)

    print(f"Training LSTM model for {epochs} epochs")

    for epoch in range(1, epochs+1):
        model.train()

        optimizer.zero_grad()   #Reset gradeints
        predictions = model(X_train)    #Make predictions
        loss = criterion(predictions, y_train)  #Calculate error
        loss.backward() #back propogation
        optimizer.step()    #update weights

        if epoch%10 == 0 or epoch == epochs:
            model.eval()

            with torch.no_grad():
                test_preds = model(X_test)
                test_loss = criterion(test_preds, y_test)
            print(f"Epoch [{epoch:02d}/{epochs:02d}] | Train Loss: {loss.item():.6f} | Test Loss: {test_loss.item():.6f}")
    print("Model training complete")
    return model

def predict_next_price(model, recent_data: np.ndarray, close_min, close_max):

    model.eval()
    with torch.no_grad():
        # Ensure tensor has shape (1, 30, 3)
        if isinstance(recent_data, np.ndarray):
            input_tensor = torch.tensor(recent_data, dtype=torch.float32).unsqueeze(0)
        else:
            input_tensor = recent_data.unsqueeze(0)
        scaled_prediction = model(input_tensor).item()

    # Un-scale back to real price:
    # Price = Scaled * (Max - Min) + Min
    real_price = scaled_prediction * (close_max - close_min) + close_min
    return round(real_price, 2)


def evaluate_model(model, X_test, y_test, close_min, close_max):
    # Run the trained model on the test set and un-scale prices for charting
    model.eval()
    with torch.no_grad():
        scaled_preds = model(X_test).squeeze(1).numpy()

    scaled_actual = y_test.squeeze(1).numpy()

    # Convert both lists back to real prices
    actual_prices = scaled_actual * (close_max - close_min) + close_min
    predicted_prices = scaled_preds * (close_max - close_min) + close_min
    return actual_prices, predicted_prices