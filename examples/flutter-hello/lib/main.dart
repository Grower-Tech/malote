import 'package:flutter/material.dart';

void main() => runApp(const MaterialApp(
      debugShowCheckedModeBanner: false,
      home: Scaffold(
        body: Center(
          child: Text('Olá do malote\nFlutter',
              textAlign: TextAlign.center, style: TextStyle(fontSize: 24)),
        ),
      ),
    ));
