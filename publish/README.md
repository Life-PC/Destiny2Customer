# publish/ — GitHub 公開用（自作スクリプトのみ）

このフォルダーには、自分たちで書いたコードだけを置く。Bungie 由来のデータ（モデル・テクスチャ・シェーダー・抽出結果・プレビュー画像・zip）は含めない。それらはすべて `_work/`（.gitignore 済み）に置く。

## recolor/ — 敵の独自配色とポーズ
| ファイル | 役割 |
|---|---|
| `sens.py` | マテリアルの cb0 定数のうち、どれが色を決めているかを調べる（1つずつ緑に替えて焼き、変化した面積を測る） |
| `recolor.py` | 色の定数をテーマ配色に差し替えてアルベドを焼き直し、テクスチャだけを替えた glb を書き出す。`python recolor.py <敵フォルダー> <出力先> <テーマ>` |
| `prev.py` | Blender（ヘッドレス）で glb のプレビューを1枚描く |
| `pose.py` | glb に抽出済みアニメーション（FBX）を当て、指定した時刻（0〜1、カンマ区切り）のポーズを描く |

必要なもの: `tools/d2shader_bake.py`（このリポジトリ）、Blender 5.x、numpy、Pillow、手元の抽出データ。
注意: `recolor.py` の色の対応表（ROLES）は今のところホブゴブリン専用。アニメーションは種類が Base / Replacement のものだけが単体でポーズになる（Additive は差分なので静止姿勢のままに見える）。

## shader_decode/ — 第3版 指示7 の参考スクリプト
ピクセルシェーダーの主装甲出力（smooth / AO / metal）を解読・検証したスクリプト。実行には手元の抽出データが必要。

## battle3d/ — バトル用の敵画像と、アニメ付き 3D モデル
| ファイル | 役割 |
|---|---|
| `recolor_auto.py` | どの敵でも使える色替え。マテリアルごとに色の定数を自動で見つけ、明るさの順に main / dark / light に分けてテーマ色に差し替える。色がテクスチャ側にある敵（スラルなど）は、焼いた色を明るさを保ったまま着色する |
| `battle_render.py` | 待機アニメ（加算用は飛ばす）でポーズを付け、右向き 3/4 視点・EEVEE・リムライトで透過 PNG を描く |
| `export_anim.py` | 待機・攻撃・被弾・死亡のクリップを NLA トラックにして、アニメ付き glb を書き出す |
| `run_all.sh` | 全敵: 色替え（テーマ = `battle/content.js` の弱点属性）→ 描画 → 切り抜き → `battle/art/enemies_3d/<key>.png` |
| `export_all.sh` | 全敵のアニメ付き glb と、ビューアー用の `models.json` |

ゲームでは `battle/?art=3d` で `art/enemies_3d/` の画像を使う（画像は git 対象外。無いときは今までのドット絵に戻る）。
`battle/?art=live` では 3D モデルそのものを戦闘画面で動かす（`battle/enemy3d.js`。攻撃・被弾・撃破でそれぞれのアニメーションを再生。モデルが無いときは画像 → ドット絵の順に戻る）。

## viewer3d/ — Web の 3D ビューアー
three.js（CDN）で glb を表示し、アニメーションを切り替える。リポジトリのルートで静的サーバーを立て、
`/publish/viewer3d/index.html?list=/_work/battle3d/models.json` を開く（既定もこの一覧）。

## guardian/ — ガーディアン（プレイヤー）の 3D モデル
| ファイル | 役割 |
|---|---|
| `export_armor.py` | Charm（画面なし）で鎧のアイテムハッシュ → 実体 → FBX。ガーディアンの骨格 80C304B9 を override skeleton に渡すとスキンウェイト付きで出る（`_0` = 女性、`_1` = 男性） |
| `dye_bake.py` | 鎧の gear テクスチャ（albedo + dyemap）から独自配色で色を焼く。dyemap の色で枠が決まる: 黒 = 装甲、赤 = 装甲アクセント、黄 = 布、緑 = 布アクセント、シアン = インナー・ブーツ、青 = インナーアクセント |
| (新しめの防具・エキゾチック) | dyemap が無い部位は頂点属性 `slots` が染色枠（R 85/170/255 = 装甲 / 装甲アクセント / 布、G 85/170/255 = 布アクセント / インナー / インナーアクセント）。`dye_bake.py` は灰色の質感だけ焼き、`assemble.py` が頂点色で塗る |
| `assemble.py` | 骨格 + 5 部位を 1 体に組み立てて glb に。メッシュの頂点はもともと骨と同じ空間なので、リグ直下に変換なしで付ける。手は鎧ではなく体の実体 80C304B9 にある。`CLIPS="idle_1=<fbx>,..."` でアニメを骨ごとのワールド姿勢で写して NLA トラックに |
| `export_weapon.py` | 武器アイテムの全パーツ（装飾込み）を FBX に。最初の実体がメインの外装。頂点属性 `slots` の R 値が塗り分け（103 = メイン塗装、255 = 黒い金属、23 = グレー部品、G 23 = トリム）。`assemble.py` に `WEAPON="<dir>|part,..."` で右手のグリップ骨に付く |
| `scan_anims.py` | ガーディアンのアニメ 2,160 本の名前・種類（Base / Additive / Replacement）・頭や腰の高さ・移動量を計測 |

クラス別: `OUT=<dir> export_armor.py <5部位>` → `dye_bake.py <dir> <tex> titan_hero|hunter_hero|warlock_hero` → `G=<dir> TEX=<tex> assemble.py`。

| `export_armor_batch.py` | 防具を一括で書き出す（Charm を 1 回だけ起動、男性の実体のみ、済みはスキップ）。`python export_armor_batch.py <ハッシュ一覧> <出力先>` |

## armor3d/ — 部位ごとに付け替えられる 3D ガーディアン
ゲームの 5 部位（頭・腕・胴・脚・クラス装備）を個別に付け替え、その場で 3D モデルも着替える仕組み。
| ファイル | 役割 |
|---|---|
| `tex_prep.py` | 部位ごとのテクスチャ: albedo → 灰色の質感（256px）、dyemap → 染色枠マップ（256px） |
| `piece_convert.py` | Blender: 1 部位を軽い glb に（Draco 圧縮、平均約 0.1MB）。色は焼かない。dyemap のある部位は染色枠マップを emissive テクスチャに、無い部位は頂点色 `slots` を COLOR_0 に入れ、マテリアルの extras `d2_dye` に `map` / `vertex` |
| `convert_all.sh` | 書き出し済みの全部位を変換して `battle/art/armor3d/parts/` と `parts.json` を更新 |

体（骨格・手・ライフル・クラス別アニメ）は `assemble.py` を防具なし（空フォルダの `G`）で回した `rig_<クラス>.glb`。
ゲーム（`battle/enemy3d.js` の `createGuardian` / `setPieces`）は部位 glb の SkinnedMesh を体の同名の骨に付け直し、
シェーダーで「灰色の質感 × 染色枠ごとのクラス配色」に塗る。付け替えは変わった部位の glb だけを読み込む。
3D モデルの無い部位（古いコモン・レア、D2 から取り込んだ防具）は、そのクラスの最初のシリーズの同じ部位で代用。

ゲームでは `?art=live` のとき、GEAR 画面とバトルのプレイヤーを 3D で描く（バトルは `updatePlayer`。射撃・近接・グレネード・スーパー・被弾で対応するクリップ）。
