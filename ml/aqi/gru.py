"""GRU sequence model over the last 168 hours (shared by train.py and the app's inference)."""
SEQ = 168
SEQ_COLS = ["aqi_lag0", "pm2_5_0", "pm10_0", "nitrogen_dioxide_0", "ozone_0", "carbon_monoxide_0", "sulphur_dioxide_0",
            "dust_0", "temperature_2m_0", "relative_humidity_2m_0", "precipitation_0", "wind_speed_10m_0",
            "boundary_layer_height_0", "wind_sin", "wind_cos", "hour_sin", "hour_cos", "doy_sin", "doy_cos"]


def make_net(n_features: int, n_cities: int, n_out: int = 3):
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.emb = nn.Embedding(n_cities, 8)
            self.gru = nn.GRU(n_features + 8, 128, num_layers=2, batch_first=True, dropout=0.1)
            self.head = nn.Sequential(nn.Linear(128, 64), nn.GELU(), nn.Linear(64, n_out))

        def forward(self, x, c):
            e = self.emb(c)[:, None, :].expand(-1, x.shape[1], -1)
            out, _ = self.gru(torch.cat([x, e], -1))
            return self.head(out[:, -1])

    return Net()
