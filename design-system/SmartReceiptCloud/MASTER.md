# SmartReceipt Cloud VN - Design System MASTER

## 1. Dinh huong Tham my (Aesthetic Direction)
**Editorial Financial Ledger & Thermal Paper Studio**
- Ket hop cam giac so sach ke toan bien tap (editorial ledger) voi hoa don giay nhiet (thermal paper).
- Tranh xa giao dien tim/xanh AI dai tra; su dung bang mau giay am, muc in dam va xanh ngoc luc bao tai chinh.

## 2. Bang Mau (Color Tokens)
### Che do Sang (Light Mode - Mac dinh)
- Nen studio giay am (`--bg-canvas`): `#F6F4EE`
- The hoa don trang (`--bg-surface`): `#FFFFFF`
- Nen phu (`--bg-subtle`): `#EFECE4`
- Vien da am (`--border-stone`): `#E2DDD3`
- Mau chinh Xanh ngoc luc bao dam (`--brand-primary`): `#0F5C4D`
- Mau chinh hover (`--brand-primary-hover`): `#0B463A`
- Diem nhan Dat nung (`--brand-accent`): `#C86D2D`
- Chu muc dam (`--text-ink`): `#181C1B`
- Chu phu (`--text-muted`): `#5A6260`
- Canh bao do tin cay thap (`--status-warning`): `#B45309` / nen `#FEF3C7`
- Thanh cong (`--status-success`): `#15803D` / nen `#DCFCE7`
- Loi (`--status-danger`): `#B91C1C` / nen `#FEE2E2`

### Che do Toi (Dark Mode)
- Nen studio toi (`--bg-canvas`): `#0B1215`
- The hoa don toi (`--bg-surface`): `#131D21`
- Nen phu toi (`--bg-subtle`): `#19262B`
- Vien toi (`--border-stone`): `#233339`
- Mau chinh (`--brand-primary`): `#10B981`
- Mau chinh hover (`--brand-primary-hover`): `#059669`
- Diem nhan (`--brand-accent`): `#E07A38`
- Chu chinh (`--text-ink`): `#F1F5F3`
- Chu phu (`--text-muted`): `#94A3A0`

## 3. Kieu Chu (Typography)
- Chu giao dien: `Be Vietnam Pro` (Google Fonts) - ho tro day du tieng Viet co dau.
- Chu so lieu & ma: `JetBrains Mono` (Google Fonts) - dung cho so tien VND, ngay hoa don, do tin cay %, S3 key va nhat ky CloudWatch.

## 4. Bo Cuc & Thanh Phan (Layout & Components)
- The hoa don co vien manh `1px solid var(--border-stone)`, bo goc `10px`, bong do nhe va duong ke ngang net dut (`dashed`) mo phong giay nhiet.
- 5 Danh muc chuan:
  1. `FOOD_BEVERAGE` - An uong & Do uong (`#0F5C4D`)
  2. `GROCERIES` - Sieu thi & Nhu yeu pham (`#C86D2D`)
  3. `TRANSPORT` - Di chuyen & Xang xe (`#1D4ED8`)
  4. `UTILITIES` - Hoa don & Tien ich (`#7C3AED`)
  5. `OTHER` - Khac (`#5A6260`)
- Khong dung emoji trong giao dien; chi su dung bieu tuong vector tu `lucide-react`.
