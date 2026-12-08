Pages without a QR code:

| Layouts | Noise | Pipeline | Header fields | Line items F1 | Invoice exact | Auto-accepted | Silent errors | Silent errors, amounts and NIFs |
|---|---|---|---:|---:|---:|---:|---:|---:|
| dev | clean | OCR + rules | 97.7% | 0.947 | 70.7% | 80.0% | 10.7% | 0.0% |
| dev | clean | + repair | 98.2% | 0.998 | 86.7% | 98.7% | 12.0% | 0.0% |
| dev | light | OCR + rules | 97.2% | 0.912 | 60.0% | 72.0% | 12.0% | 0.0% |
| dev | light | + repair | 98.0% | 1.000 | 84.0% | 100.0% | 16.0% | 0.0% |
| dev | heavy | OCR + rules | 91.3% | 0.672 | 21.3% | 34.7% | 13.3% | 0.0% |
| dev | heavy | + repair | 92.2% | 0.878 | 46.7% | 81.3% | 34.7% | 0.0% |
| dev | all | OCR + rules | 95.4% | 0.845 | 50.7% | 62.2% | 12.0% | 0.0% |
| dev | all | + repair | 96.1% | 0.960 | 72.4% | 93.3% | 20.9% | 0.0% |
| unseen | clean | OCR + rules | 97.0% | 0.913 | 40.0% | 60.0% | 20.0% | 0.0% |
| unseen | clean | + repair | 97.0% | 0.995 | 72.0% | 92.0% | 20.0% | 0.0% |
| unseen | light | OCR + rules | 97.0% | 0.913 | 40.0% | 60.0% | 20.0% | 0.0% |
| unseen | light | + repair | 97.5% | 0.995 | 76.0% | 96.0% | 20.0% | 0.0% |
| unseen | heavy | OCR + rules | 87.5% | 0.627 | 24.0% | 32.0% | 8.0% | 0.0% |
| unseen | heavy | + repair | 88.0% | 0.843 | 44.0% | 72.0% | 28.0% | 0.0% |
| unseen | all | OCR + rules | 93.8% | 0.822 | 34.7% | 50.7% | 16.0% | 0.0% |
| unseen | all | + repair | 94.2% | 0.947 | 64.0% | 86.7% | 22.7% | 0.0% |

Pages with the fiscal QR code:

| Noise | QR read | Pipeline | Header fields | Line items F1 | Invoice exact | Auto-accepted | Silent errors | Silent errors, amounts and NIFs |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| clean | 100.0% | + repair | 97.9% | 0.998 | 83.0% | 97.0% | 14.0% | 0.0% |
| clean | 100.0% | + QR + repair | 100.0% | 0.998 | 98.0% | 98.0% | 0.0% | 0.0% |
| light | 100.0% | + repair | 97.9% | 0.999 | 82.0% | 99.0% | 17.0% | 0.0% |
| light | 100.0% | + QR + repair | 100.0% | 0.999 | 99.0% | 99.0% | 0.0% | 0.0% |
| heavy | 94.0% | + repair | 91.1% | 0.870 | 46.0% | 79.0% | 33.0% | 0.0% |
| heavy | 94.0% | + QR + repair | 99.5% | 0.877 | 77.0% | 80.0% | 3.0% | 0.0% |
| all | 98.0% | + repair | 95.6% | 0.957 | 70.3% | 91.7% | 21.3% | 0.0% |
| all | 98.0% | + QR + repair | 99.8% | 0.959 | 91.3% | 92.3% | 1.0% | 0.0% |

Per field:

| Field | OCR + rules | + repair | With QR code |
|---|---:|---:|---:|
| `invoice_number` | 96.3% | 96.3% | 99.7% |
| `atcud` | 75.7% | 75.7% | 99.0% |
| `issue_date` | 99.7% | 99.7% | 100.0% |
| `supplier.nif` | 99.7% | 99.7% | 100.0% |
| `customer.nif` | 99.7% | 99.7% | 100.0% |
| `net_total` | 96.3% | 98.0% | 100.0% |
| `vat_total` | 97.3% | 98.0% | 100.0% |
| `gross_total` | 95.3% | 98.0% | 100.0% |
| `lines` | 61.7% | 92.3% | 92.3% |
