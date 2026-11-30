# Real City Generator（Blender アドオン）

実在する場所を地図で選び、OpenStreetMap のデータと実際の標高から 3D の街を Blender 内に生成するアドオンです。
対応バージョンは Blender 4.2 以降（Blender 5.3 で動作確認済み）、レンダーエンジンは EEVEE と Cycles に対応しています。

![渋谷（600 m 四方）を生成した例](docs/images/render_day.jpg)

| 夜景（21 時） | 歩行者目線（Walk カメラ） |
|---|---|
| ![夜景](docs/images/render_night.jpg) | ![歩行者目線](docs/images/render_street.jpg) |

上の 3 枚は、いずれも EEVEE で 1280 × 720 にレンダリングした例です。

## インストール

1. 配布用 zip を作ります（`dist/real_city_generator-1.0.0.zip` ができます）。

   ```powershell
   python tools/build_zip.py
   ```

2. Blender で **編集 > プリファレンス > アドオン** を開き、右上の ▼ メニューから **ディスクからインストール** を選んで、上の zip を指定します。
3. **プリファレンス > システム > ネットワーク > オンラインアクセスを許可** をオンにします。オフにしている場合は、ローカルの .osm ファイルしか使えません。
4. 3D ビューポートで `N` キーを押してサイドバーを開き、**Real City** タブを使います。

## 使い方

<img src="docs/images/panel.png" align="right" width="250" alt="Real City タブのパネル">

### 1. 範囲を選ぶ（Area）

範囲は次の 3 つの方法で指定できます。どの範囲も最大 4 × 4 km です。

- **マップ（Open Map）**：ブラウザで地図が開きます（下図）。
- **座標（Coordinates）**：中心の緯度・経度と一辺の長さ（km）を入力します。プルダウンからプリセット（渋谷、祇園、マンハッタン、パリなど）を選んで ✓ を押すこともできます。
- **.osm File**：ローカルの OSM ファイルを読み込みます。オフラインでも使えます。

### 2. 生成する（Generate）

品質を **Draft / バランス / Ultra** から選び、**Generate City** を押します。
生成中はプログレスバーに経過時間が、その下に処理中の内容が表示されます。中止するときは **Cancel** ボタンか Esc を押してください。
ダウンロードしたデータはキャッシュに保存され、同じ範囲（またはその内側の範囲）は 2 回目から数秒で生成できます。
**Remove City** を押すと、生成した街を削除します。

### 3. ライティングとカメラ（Lighting & Cameras）

時刻、日付（Day of Year）、霞（Haze）を設定して **Apply Sun & Sky** を押すと、太陽と空が設定されます。21 時など日没後の時刻にすると夜景になります。
カメラは次の 4 種類から選べます。

| ボタン | 内容 |
|---|---|
| Hero | 街全体を斜め上から見下ろす構図 |
| Orbit | 街の周りを 1 周するアニメーション |
| Flyover | 幹線道路に沿って上空を飛ぶアニメーション |
| Walk | 道路上の目線の高さに置くカメラ。ビューポートで `` Shift+` `` を押すと、WASD とマウスで歩き回れます |

<br clear="right">

### 地図で範囲を選ぶ

![地図ピッカー](docs/images/map_picker.jpg)

1. パネルの **Open Map** を押すと、ブラウザで地図が開きます。
2. 左上の検索欄に地名を入れて **Search** を押します。または **Drag a box** を押してから、地図上をドラッグして範囲を描きます。**Box at map center** を押すと、右のプルダウンで選んだ大きさの範囲が地図の中心に置かれます。
3. オレンジ色の **Send to Blender** を押すと範囲が Blender に送られ、パネルが「マップ」モードに切り替わります。
4. Blender に戻って **Generate City** を押します。

地図ページは、Blender を起動している間だけ使えます。

## 生成されるもの

| レイヤー | 内容 |
|---|---|
| 地形 | AWS Terrain Tiles による実標高。海岸線がある場所では海面も作成。周囲の地面を地平線まで延長 |
| 建物 | `height`、`building:levels`、`min_height`、`building:part` を反映。屋根の形（切妻・寄棟・方形・陸屋根）、窓と店舗のファサード（プロシージャル）、屋上の設備（北米では給水タンク）、地域ごとの色合い |
| 道路 | 道路の種別と車線数に応じた幅、縁石付きの歩道（交差点では切り欠き）、中央線と車線、停止線、横断歩道、駐車場、広場、歩道、橋（橋脚付き） |
| 鉄道・水域 | 線路（バラストとレール）、川、運河、湖、池 |
| 緑地 | 公園、森林、芝生、砂浜。OSM に登録された樹木に加え、緑地にも樹木を自動配置 |
| 街路設備 | 街灯、信号機、ベンチ、消火栓、駐車中の車（Geometry Nodes のインスタンスなので軽量） |
| 夜景 | 窓の明かりがランダムに点灯し、街灯と店舗が発光 |

## 制限事項

- 仕上がりは OSM の登録内容によって変わります。高さが登録されていない建物は、用途と面積から高さを推定しています。
- 屋根の形の再現は 4 角形の建物に限られます。それ以外の形の屋根は陸屋根か方形屋根になります。
- 非常階段、バルコニー、ランドマークの個別モデル、交差点の縁石の丸めは未対応です。

## 開発用

```powershell
python tools/test_planner.py 35.6595 139.7005 0.6 BALANCED
```

上のコマンドは Blender を使わずに、データの取得と形状の計算を検証します。

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup --python tools/blender_test.py -- 35.6595 139.7005 0.6 BALANCED out.png 15
```

上のコマンドは Blender 上で生成からレンダリングまでを通しで実行します。

## ライセンス

GNU General Public License v3.0 以降（[LICENSE](LICENSE) を参照）。

## クレジット

地図データ © OpenStreetMap contributors（ODbL）。レンダリング画像や動画を公開するときは、このクレジットを表記してください。
標高データ：AWS Terrain Tiles（Mapzen / USGS / SRTM ほか）。
