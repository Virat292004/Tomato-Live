$api = 'http://127.0.0.1:8000/api'
function Send-TomatoRequest($path,$payload,$headers=@{}) {
  Invoke-RestMethod -Method Post -Uri "$api/$path" -Headers $headers -ContentType 'application/json' -Body ($payload | ConvertTo-Json -Depth 6 -Compress)
}
$point = @{lat=22.5726;lng=88.3639}
$actors = Send-TomatoRequest 'eval/actors' @{customers=1;restaurants=1;riders=1;rider_capacity=2;near=$point}
$customer = @{Authorization="Bearer $($actors.customers[0].token)"}
$shop = @{Authorization="Bearer $($actors.restaurants[0].token)"}
$r = $actors.riders[0]
$rider = @{Authorization="Bearer $($r.token)"}
$body = @{restaurant_id=$actors.restaurants[0].id;total=500;delivery=@{lat=22.58;lng=88.37}}
$key = $customer + @{'Idempotency-Key'=[guid]::NewGuid().ToString()}
$order = Send-TomatoRequest 'orders' $body $key
$id = $order.id
$order | Select-Object id,status,total
if ((Send-TomatoRequest 'orders' $body $key).id -ne $id) { throw 'Duplicate' }
docker compose exec -T api python simulator/payment.py $id 500
Send-TomatoRequest "orders/$id/status" @{status='ACCEPTED'} $shop

Send-TomatoRequest "riders/$($r.id)/location" $point $rider
Send-TomatoRequest "orders/$id/status" @{status='READY'} $shop
$offer = $null
for ($i=0; $i -lt 30 -and !$offer; $i++) {
  Start-Sleep -Milliseconds 500
  $offer = (Invoke-RestMethod "$api/riders/$($r.id)/offers" -Headers $rider).offers | Where-Object order_id -eq $id
}
if (!$offer) { throw 'Check the worker and competing riders' }
Send-TomatoRequest "riders/$($r.id)/offers/$($offer.offer_id)/accept" @{} $rider

Send-TomatoRequest "orders/$id/status" @{status='PICKED_UP'} $rider
Send-TomatoRequest "riders/$($r.id)/location" @{lat=22.576;lng=88.367} $rider
curl.exe -sN --max-time 3 -H "Authorization: $($customer.Authorization)" "$api/orders/$id/track"
Send-TomatoRequest 'support/ask' @{order_id=$id;question='Where is my order and how long until delivery?'} $customer
Send-TomatoRequest "orders/$id/status" @{status='DELIVERED'} $rider
Invoke-RestMethod "$api/orders/$id/timeline" -Headers $customer


